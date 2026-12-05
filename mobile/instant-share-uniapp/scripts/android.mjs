/*
 * Purpose: Prepare reproducible offline Android assets, signed packages and device debug sessions.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const project = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const native = join(project, "native/android");
const environment = { ...process.env };
const localFile = join(project, ".env.local");
const configNames = new Set(["DCLOUD_ANDROID_SDK", "DCLOUD_ANDROID_LIBS", "DCLOUD_APP_KEY", "ANDROID_HOME",
  "ANDROID_SDK_ROOT", "HBUILDERX_CLI", "SNAPGET_ANDROID_SIGNING_DIR", "DCLOUD_PROPERTIES_XML"]);
if (existsSync(localFile)) {
  for (const line of readFileSync(localFile, "utf8").split(/\r?\n/)) {
    const separator = line.indexOf("=");
    const name = line.slice(0, separator);
    if (separator > 0 && configNames.has(name) && !environment[name]) environment[name] = line.slice(separator + 1);
  }
}
const manifest = JSON.parse(readFileSync(join(project, "apps/mobile/src/manifest.json"), "utf8"));
const packageName = manifest["app-plus"].distribute.android.packagename;

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { cwd: project, env: environment, stdio: "inherit", ...options });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} failed (${result.status}).`);
  return result;
}

function output(command, args) {
  const result = run(command, args, { stdio: ["ignore", "pipe", "pipe"], encoding: "utf8" });
  return result.stdout;
}

function locate(directory, filename, depth = 0) {
  if (!existsSync(directory) || depth > 7) return [];
  const result = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.name.startsWith(".") || entry.name === "build") continue;
    const path = join(directory, entry.name);
    if (entry.isFile() && entry.name === filename) result.push(path);
    else if (entry.isDirectory()) result.push(...locate(path, filename, depth + 1));
  }
  return result;
}

function prepare(variant) {
  if (!environment.DCLOUD_ANDROID_SDK || !existsSync(environment.DCLOUD_ANDROID_SDK)) {
    throw new Error("缺少 DCloud Android 离线 SDK；下载与资源编译器匹配的 SDK，解压并在 .env.local 设置 DCLOUD_ANDROID_SDK。");
  }
  if (!environment.DCLOUD_APP_KEY) throw new Error("请在 .env.local 设置 DCLOUD_APP_KEY。");
  const sdk = resolve(environment.DCLOUD_ANDROID_SDK);
  if (!environment.DCLOUD_ANDROID_LIBS) {
    const candidates = locate(sdk, "uniapp-v8-release.aar");
    const preferred = candidates.find((path) => path.includes("HBuilder-Integrate-AS")) ?? candidates[0];
    if (!preferred) throw new Error("SDK 中未找到 uniapp-v8-release.aar；设置 DCLOUD_ANDROID_LIBS 为官方示例的运行时 libs 目录。");
    environment.DCLOUD_ANDROID_LIBS = dirname(preferred);
  }
  const properties = environment.DCLOUD_PROPERTIES_XML ??
    locate(sdk, "dcloud_properties.xml").find((path) => path.includes("HBuilder-Integrate-AS"));
  if (!properties || !existsSync(properties)) {
    throw new Error("未找到官方示例 assets/data/dcloud_properties.xml，请设置 DCLOUD_PROPERTIES_XML。");
  }
  const resources = join(project, "apps/mobile/dist/build/app");
  if (!existsSync(join(resources, "manifest.json"))) throw new Error("缺少 App 资源，请先运行 pnpm build。");
  const built = JSON.parse(readFileSync(join(resources, "manifest.json"), "utf8"));
  if (built.id !== manifest.appid) throw new Error("编译产物的 AppID 与项目 manifest 不一致，请重新构建。");
  const assets = join(native, "app/build/generated/assets");
  const www = join(assets, "apps", manifest.appid, "www");
  rmSync(join(assets, "apps"), { recursive: true, force: true });
  mkdirSync(www, { recursive: true });
  cpSync(resources, www, { recursive: true });
  mkdirSync(join(assets, "data"), { recursive: true });
  cpSync(properties, join(assets, "data/dcloud_properties.xml"));
  writeFileSync(join(assets, "data/dcloud_control.xml"),
    `<?xml version="1.0" encoding="utf-8"?><hbuilder debug="${variant === "debug"}"><apps><app appid="${manifest.appid}" appver="${manifest.versionName}"/></apps></hbuilder>\n`);
  const signing = environment.SNAPGET_ANDROID_SIGNING_DIR ?? join(native, "signing.local");
  if (!existsSync(join(signing, "snapget.keystore")) || !existsSync(join(signing, "password.txt"))) {
    throw new Error("缺少已登记 AppKey 的签名身份；请配置 SNAPGET_ANDROID_SIGNING_DIR，或先运行 pnpm android:signing create。");
  }
  environment.SNAPGET_ANDROID_SIGNING_DIR = resolve(signing);
}

function packageAndroid(variant, format, skipResources = false) {
  if (!skipResources) run("pnpm", ["build"]);
  prepare(variant);
  const suffix = variant === "debug" ? "Debug" : "Release";
  run(join(native, "gradlew"), ["-PandroidApp=true", `:app:${format === "aab" ? "bundle" : "assemble"}${suffix}`], { cwd: native });
  const artifact = format === "apk"
    ? join(native, `app/build/outputs/apk/${variant}/app-${variant}.apk`)
    : join(native, `app/build/outputs/bundle/${variant}/app-${variant}.aab`);
  if (!existsSync(artifact)) throw new Error("Gradle 未产出预期安装包。");
  const keystoreSha = output("node", ["scripts/android-signing.mjs", "info"]).match(/SHA256: ([A-F0-9:]+)/)?.[1].replaceAll(":", "").toLowerCase();
  if (format === "apk") {
    const sdk = environment.ANDROID_HOME ?? environment.ANDROID_SDK_ROOT;
    if (!sdk) throw new Error("请设置 ANDROID_HOME 以验证 APK 签名。");
    const tools = readdirSync(join(sdk, "build-tools")).sort((first, second) => first.localeCompare(second, undefined, { numeric: true })).at(-1);
    run(join(sdk, "build-tools", tools, "apksigner"), ["verify", "--print-certs", artifact]);
    const apkSha = output(join(sdk, "build-tools", tools, "apksigner"), ["verify", "--print-certs", artifact]).match(/certificate SHA-256 digest: ([a-f0-9]+)/)?.[1];
    if (!keystoreSha || keystoreSha !== apkSha) throw new Error("APK 签名与登记的项目签名不匹配。");
  } else {
    run("jarsigner", ["-verify", artifact]);
    const bundleSha = output("keytool", ["-J-Duser.language=en", "-printcert", "-jarfile", artifact])
      .match(/SHA256: ([A-F0-9:]+)/)?.[1].replaceAll(":", "").toLowerCase();
    if (!keystoreSha || keystoreSha !== bundleSha) throw new Error("AAB 签名与登记的项目签名不匹配。");
  }
  console.log(`产物：${artifact}`);
  return artifact;
}

async function debugAndroid(serial, avd) {
  run("adb", ["start-server"]);
  function runningEmulator() {
    const emulators = output("adb", ["devices"]).split("\n").map((line) => line.split(/\s+/))
      .filter((parts) => parts[0].startsWith("emulator-") && parts[1] === "device");
    return emulators.find((parts) => !avd ||
      output("adb", ["-s", parts[0], "emu", "avd", "name"]).trim().split("\n")[0].trim() === avd)?.[0];
  }
  let device = serial;
  if (!device) device = runningEmulator();
  if (!device && avd) {
    const child = spawn("emulator", ["-avd", avd], { env: environment, detached: true, stdio: "ignore" });
    child.unref();
  } else if (!device && !serial) {
    const available = output("emulator", ["-list-avds"]).trim().split("\n").filter(Boolean);
    if (available.length) {
      const child = spawn("emulator", ["-avd", available[0]], { env: environment, detached: true, stdio: "ignore" });
      child.unref();
    } else device = output("adb", ["devices"]).split("\n").map((line) => line.split(/\s+/)).find((parts) => parts[1] === "device")?.[0];
  }
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    if (!device) device = runningEmulator();
    if (device && output("adb", ["-s", device, "shell", "getprop", "sys.boot_completed"]).trim() === "1") break;
    console.log("等待 Android 设备启动…");
    await new Promise((resolveWait) => setTimeout(resolveWait, 3000));
  }
  if (!device || Date.now() >= deadline) throw new Error("Android 启动超时；使用 --serial 指定已连接的设备。");
  const apk = packageAndroid("debug", "apk");
  run("adb", ["-s", device, "install", "-r", apk]);
  run("adb", ["-s", device, "shell", "am", "start", "-n", `${packageName}/.SnapGetEntry`]);
  run("adb", ["-s", device, "logcat", "-v", "time", "AndroidRuntime:E", "chromium:I", "weex:V", "uni-app:V", "*:S"]);
}

try {
  const [action, ...args] = process.argv.slice(2);
  if (action === "package") {
    if (args.length > 2 || !["debug", "release"].includes(args[0] ?? "release") || !["apk", "aab"].includes(args[1] ?? "apk")) {
      throw new Error("Usage: pnpm package:android [debug|release] [apk|aab]");
    }
    packageAndroid(args[0] ?? "release", args[1] ?? "apk");
  } else if (action === "prepare" && args.length === 0) {
    prepare("debug");
  } else if (action === "debug") {
    if (args.length !== 0 && (args.length !== 2 || !["--serial", "--avd"].includes(args[0]))) {
      throw new Error("Usage: pnpm debug:android [--serial DEVICE|--avd AVD]");
    }
    await debugAndroid(args[0] === "--serial" ? args[1] : undefined, args[0] === "--avd" ? args[1] : undefined);
  } else throw new Error("Usage: android.mjs [package|prepare|debug]");
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
