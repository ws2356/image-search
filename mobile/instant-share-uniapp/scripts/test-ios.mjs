/**
 * Purpose: Run simulator tests against an isolated instance of the real desktop protocol.
 * Author: GPT-5 (Codex)
 * Created: 2026-12-09
 */
import { spawn, spawnSync } from "node:child_process";
import { createWriteStream, readFileSync } from "node:fs";
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

const project = resolve(import.meta.dirname, "..");
const repository = resolve(project, "../..");
const directory = resolve(project, "native/ios/build/tests", `run-${Date.now()}`);
await mkdir(directory, { recursive: true });
const environment = { ...process.env, DEVELOPER_DIR: process.env.DEVELOPER_DIR ?? "/Applications/Xcode.app/Contents/Developer" };
const logPath = resolve(directory, "test.log");
const log = createWriteStream(logPath);
let fixture;
let runner;
const options = process.argv.slice(2);
const upgrade = options.includes("--upgrade");

async function command(file, args, options = {}) {
  const child = spawn(file, args, { cwd: project, env: environment, stdio: "inherit", ...options });
  return await new Promise((resolveExit, reject) => {
    child.once("error", reject);
    child.once("exit", code => code === 0 ? resolveExit() : reject(new Error(`${file} exited ${code}`)));
  });
}

async function prepareUpgradeScene(simulator, booted) {
  const legacy = resolve(directory, "Legacy.app");
  await mkdir(legacy);
  await copyFile(resolve(project, "scripts/fixtures/LegacySnapGet-Info.plist"), resolve(legacy, "Info.plist"));
  const sdk = spawnSync("xcrun", ["--sdk", "iphonesimulator", "--show-sdk-path"], { env: environment, encoding: "utf8" });
  if (sdk.status !== 0) throw new Error(sdk.stderr || "Could not locate the simulator SDK");
  await command("xcrun", ["--sdk", "iphonesimulator", "swiftc", "-parse-as-library",
    "-target", `${process.arch === "arm64" ? "arm64" : "x86_64"}-apple-ios15.0-simulator`,
    "-sdk", sdk.stdout.trim(), resolve(project, "scripts/fixtures/LegacySnapGet.swift"),
    "-module-cache-path", resolve(directory, "module-cache"), "-o", resolve(legacy, "SnapGet")]);
  await command("codesign", ["--force", "--sign", "-", legacy]);
  if (!booted) await command("xcrun", ["simctl", "boot", simulator]);
  await command("xcrun", ["simctl", "bootstatus", simulator, "-b"]);
  // Keep the container intact: removing the old app would hide this upgrade regression.
  await command("xcrun", ["simctl", "install", simulator, legacy]);
  await command("xcrun", ["simctl", "launch", simulator, "net.boldman.instant-share"]);
  await command("xcrun", ["simctl", "launch", simulator, "com.apple.Preferences"]);
  const container = spawnSync("xcrun", ["simctl", "get_app_container", simulator, "net.boldman.instant-share", "data"],
    { env: environment, encoding: "utf8" });
  if (container.status !== 0) throw new Error(container.stderr || "Could not locate the legacy app container");
  const state = resolve(container.stdout.trim(),
    "Library/Saved Application State/net.boldman.instant-share.savedState/KnownSceneSessions/data.data");
  const deadline = Date.now() + 15_000;
  while (Date.now() < deadline) {
    const data = await readFile(state).catch(() => null);
    if (data?.includes(Buffer.from("SwiftUI.AppSceneDelegate"))) {
      await writeFile(resolve(directory, "legacy-scene.data"), data);
      await command("xcrun", ["simctl", "terminate", simulator, "net.boldman.instant-share"]);
      console.log("Legacy SwiftUI scene persisted. Xcode will install the replacement without deleting its container.");
      return;
    }
    await new Promise(resolveDelay => setTimeout(resolveDelay, 250));
  }
  throw new Error("The fixture did not persist a SwiftUI scene. Use a separate simulator without an incompatible UIKit scene.");
}

try {
  await command("bash", ["scripts/ios.sh", "prepare"]);
  const devices = spawnSync("xcrun", ["simctl", "list", "devices", "available", "--json"], { env: environment, encoding: "utf8" });
  if (devices.status !== 0) throw new Error(devices.stderr || "Could not list iOS simulators");
  const allAvailable = Object.entries(JSON.parse(devices.stdout).devices)
    .filter(([runtime]) => runtime.includes("iOS"))
    .flatMap(([, list]) => list).filter(device => device.isAvailable);
  const available = allAvailable.filter(device => device.name.startsWith("iPhone"));
  let simulator = options.find(option => option !== "--upgrade") ?? process.env.SNAPGET_IOS_SIMULATOR ??
    available.find(device => device.state === "Booted")?.udid ?? available[0]?.udid;
  if (!simulator) {
    const catalog = spawnSync("xcrun", ["simctl", "list", "--json", "runtimes", "devicetypes"], { env: environment, encoding: "utf8" });
    if (catalog.status !== 0) throw new Error(catalog.stderr || "Could not list simulator runtimes");
    const { runtimes, devicetypes } = JSON.parse(catalog.stdout);
    const runtime = runtimes.find(item => item.isAvailable && item.identifier.includes(".iOS-"));
    const type = devicetypes.find(item => item.name.startsWith("iPhone"));
    if (runtime && type) {
      const created = spawnSync("xcrun", ["simctl", "create", "SnapGet iOS Tests", type.identifier, runtime.identifier], { env: environment, encoding: "utf8" });
      if (created.status !== 0) throw new Error(created.stderr || "Could not create iPhone simulator");
      simulator = created.stdout.trim();
    }
  }
  if (!simulator) throw new Error("Install an iPhone simulator runtime in Xcode first.");
  if (upgrade) await prepareUpgradeScene(simulator, allAvailable.find(device => device.udid === simulator)?.state === "Booted");

  fixture = spawn(process.env.SNAPGET_PC_PYTHON ?? resolve(repository, ".venv/bin/python"),
    ["scripts/pc-transfer-fixture.py", directory], { cwd: project, env: environment, stdio: ["pipe", "pipe", "pipe"] });
  fixture.stderr.pipe(log, { end: false });
  const ports = await new Promise((resolveReady, reject) => {
    const timer = setTimeout(() => reject(new Error("PC fixture startup timed out")), 30_000);
    fixture.once("error", error => { clearTimeout(timer); reject(error); });
    fixture.once("exit", code => { clearTimeout(timer); reject(new Error(`PC fixture exited ${code}`)); });
    createInterface({ input: fixture.stdout }).on("line", line => {
      const match = /^READY (\d+) (\d+) (\d+)$/.exec(line);
      if (match) { clearTimeout(timer); resolveReady(match.slice(1).map(Number)); }
      else log.write(line + "\n");
    });
  });
  const args = [
    "-project", "native/ios/SnapGet.xcodeproj", "-scheme", "SnapGet", "-configuration", "Debug",
    "-destination", `platform=iOS Simulator,id=${simulator}`, "-parallel-testing-enabled", "NO",
    "-derivedDataPath", "native/ios/build/derived-data", "-skipMacroValidation",
    "-resultBundlePath", resolve(directory, "Results.xcresult"),
    "CODE_SIGNING_ALLOWED=YES", "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Automatic",
    `SNAPGET_PC_CONTROL_URL=http://127.0.0.1:${ports[2]}`,
  ];
  if (process.env.SNAPGET_IOS_SOURCE_PACKAGES) args.push("-clonedSourcePackagesDirPath", process.env.SNAPGET_IOS_SOURCE_PACKAGES);
  args.push("test");
  await writeFile(resolve(directory, "invocation.json"), JSON.stringify({ simulator, upgrade, args }, null, 2));
  console.log(`Running iOS tests on ${simulator}. Evidence: ${directory}`);
  runner = spawn("xcodebuild", args, { cwd: project, env: environment, stdio: ["ignore", "pipe", "pipe"] });
  runner.stdout.pipe(log, { end: false });
  runner.stderr.pipe(log, { end: false });
  await new Promise((resolveTest, reject) => {
    runner.once("error", reject);
    runner.once("exit", code => code === 0 ? resolveTest() : reject(new Error(`iOS tests failed (${code}). See ${logPath}`)));
  });
  const summary = spawnSync("xcrun", ["xcresulttool", "get", "test-results", "summary",
    "--path", resolve(directory, "Results.xcresult"), "--format", "json"], { env: environment, encoding: "utf8" });
  if (summary.status !== 0) throw new Error(summary.stderr || "Could not verify XCTest results");
  const results = JSON.parse(summary.stdout);
  if (results.skippedTests > 0 || !(results.passedTests > 0)) {
    throw new Error(`Incomplete iOS tests: ${results.passedTests} passed, ${results.skippedTests} skipped.`);
  }
  console.log(`iOS tests passed. Results: ${resolve(directory, "Results.xcresult")}`);
} catch (error) {
  console.error(error.message);
  if (logPath) {
    try { console.error(readFileSync(logPath, "utf8").split("\n").slice(-65).join("\n")); } catch {}
  }
  process.exitCode = 1;
} finally {
  if (runner?.exitCode === null) runner.kill("SIGTERM");
  if (fixture?.exitCode === null) {
    const exited = new Promise(resolveExit => fixture.once("exit", resolveExit));
    fixture.stdin.end("\n");
    const timeout = setTimeout(() => fixture.kill("SIGTERM"), 15_000);
    await exited;
    clearTimeout(timeout);
  }
  log.end();
}
