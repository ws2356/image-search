/*
 * Purpose: Reproduce real-PC protocol checks on a selected emulator or phone without a DCloud SDK.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { spawn, spawnSync } from "node:child_process";
import { createWriteStream, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createInterface } from "node:readline";

const project = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const repository = resolve(project, "../..");
const native = join(project, "native/android");
const [serial, ...extra] = process.argv.slice(2);
const discovery = extra.length === 1 && extra[0] === "--discovery";
if (!serial || extra.length && !discovery) {
  console.error("Usage: pnpm test:device DEVICE_SERIAL [--discovery]");
  process.exit(2);
}
const adbPrefix = ["-s", serial];
let fixture;
const forwarded = [];
let log;

function run(command, args, capture = false, cwd = project) {
  const result = spawnSync(command, args, {
    cwd, env: process.env, encoding: "utf8",
    stdio: capture ? ["ignore", "pipe", "pipe"] : "inherit",
    timeout: command === "adb" ? 180_000 : undefined,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} failed: ${capture ? result.stderr : result.status}`);
  return result.stdout ?? "";
}

try {
  run("adb", [...adbPrefix, "get-state"]);
  run(join(native, "gradlew"), ["-PandroidPlatform=true", ":platform:assembleDebugAndroidTest"], false, native);
  const base = join(native, "platform/build/device-tests");
  mkdirSync(base, { recursive: true });
  const directory = mkdtempSync(join(base, "run-"));
  log = createWriteStream(join(directory, "pc.log"), { mode: 0o600 });
  fixture = spawn(process.env.SNAPGET_PC_PYTHON ?? join(repository, ".venv/bin/python"),
    ["mobile/instant-share-uniapp/scripts/pc-transfer-fixture.py", directory, ...(discovery ? ["--advertise"] : [])],
    { cwd: repository, stdio: ["pipe", "pipe", "pipe"] });
  fixture.stderr.pipe(log);
  const ports = await new Promise((resolvePorts, reject) => {
    const timer = setTimeout(() => reject(new Error("PC fixture startup timed out; see " + directory)), 30_000);
    fixture.once("error", (error) => { clearTimeout(timer); reject(error); });
    fixture.once("exit", (code) => { clearTimeout(timer); reject(new Error(`PC fixture exited (${code}); see ${directory}`)); });
    const lines = createInterface({ input: fixture.stdout });
    lines.on("line", (line) => {
      const match = /^READY (\d+) (\d+) (\d+)$/.exec(line);
      if (!match) return;
      clearTimeout(timer);
      resolvePorts(match.slice(1).map(Number));
    });
  });
  for (const port of ports) {
    run("adb", [...adbPrefix, "reverse", `tcp:${port}`, `tcp:${port}`]);
    forwarded.push(port);
  }
  run("adb", [...adbPrefix, "install", "-r", join(native, "platform/build/outputs/apk/androidTest/debug/platform-debug-androidTest.apk")]);
  const output = run("adb", [...adbPrefix, "shell", "am", "instrument", "-w",
    "-e", "fixture", `http://127.0.0.1:${ports[2]}`,
    ...(discovery ? ["-e", "discovery", "true"] : []),
    "net.boldman.snapget.platform.test/net.boldman.snapget.platform.PlatformInstrumentation"], true);
  writeFileSync(join(directory, "instrumentation.txt"), output);
  console.log(output);
  if (!output.includes(`SNAPGET_TESTS_PASSED=${discovery ? 9 : 8}`)) throw new Error("Device verification failed; see " + directory);
  console.log(`设备验证记录：${directory}`);
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
} finally {
  for (const port of forwarded) {
    spawnSync("adb", [...adbPrefix, "reverse", "--remove", `tcp:${port}`], { stdio: "ignore" });
  }
  if (fixture?.pid && fixture.exitCode === null && fixture.signalCode === null) {
    const exited = new Promise((resolveExit) => fixture.once("exit", resolveExit));
    fixture.stdin.end("\n");
    const terminate = setTimeout(() => fixture.kill("SIGTERM"), 15_000);
    const force = setTimeout(() => fixture.kill("SIGKILL"), 20_000);
    await exited;
    clearTimeout(terminate);
    clearTimeout(force);
  }
  log?.end();
}
