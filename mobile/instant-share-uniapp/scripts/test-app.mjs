/*
 * Purpose: Verify the installed debug host through its real DOM, native bridge, system intents and PC protocol.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createWriteStream, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createInterface } from "node:readline";

const project = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const repository = resolve(project, "../..");
const native = join(project, "native/android");
const [serial, ...extra] = process.argv.slice(2);
const release = extra.length === 1 && extra[0] === "--release";
if (!serial?.startsWith("emulator-") || extra.length && !release) {
  throw new Error("Usage: pnpm test:app emulator-SERIAL [--release] (requires installed APK; uses emulator host 10.0.2.2)");
}
const packageName = "net.boldman.snapget";
const fixtureComponent = "net.boldman.snapget.platform.test/net.boldman.snapget.platform.AppFixtureActivity";
const capturePath = "/data/local/tmp/snapget-app-test.png";
const evidenceRoot = join(native, "app/build/app-tests");
mkdirSync(evidenceRoot, { recursive: true });
const directory = mkdtempSync(join(evidenceRoot, "run-"));
const log = createWriteStream(join(directory, "pc.log"), { mode: 0o600 });
let fixture;
let socket;
let debugPort;
let requestId = 0;
let selectedComputerName = "SnapGet host test";
const pending = new Map();
const evidence = [];
const shellQuote = value => "'" + String(value).replaceAll("'", "'\\''") + "'";

function run(command, args, cwd = project) {
  const result = spawnSync(command, args, { cwd, encoding: "utf8", timeout: 180_000 });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command}: ${result.stderr || result.stdout}`);
  return result.stdout;
}
function adb(...args) { return run("adb", ["-s", serial, ...args]); }
function shell(...args) {
  if (args[0] === "am" && args[1] === "start") args.splice(2, 0, "-W");
  return adb("shell", args.map(shellQuote).join(" "));
}
const pause = milliseconds => new Promise(resolveWait => setTimeout(resolveWait, milliseconds));

async function until(operation, description, timeout = 20_000) {
  const deadline = Date.now() + timeout;
  let last;
  while (Date.now() < deadline) {
    try {
      const value = await operation();
      if (value) return value;
    } catch (error) { last = error; }
    await pause(150);
  }
  throw new Error(`Timed out: ${description}${last ? `; ${last.message}` : ""}`);
}

async function connect() {
  await appForeground();
  socket?.close();
  if (debugPort) adb("forward", "--remove", `tcp:${debugPort}`);
  const pid = await until(() => shell("pidof", packageName).trim(), "App process");
  debugPort = Number(adb("forward", "tcp:0", `localabstract:webview_devtools_remote_${pid}`).trim());
  const target = await until(async () => {
    const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
    return targets.find(item => item.url.endsWith("/hybrid/html/index.html"));
  }, "offline WebView", 45_000);
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolveOpen, reject) => {
    socket.onopen = resolveOpen;
    socket.onerror = reject;
  });
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (!message.id) return;
    const request = pending.get(message.id);
    if (!request) return;
    pending.delete(message.id);
    clearTimeout(request.timer);
    if (message.error) request.reject(new Error(message.error.message));
    else request.resolve(message.result);
  };
  await until(async () => (await evaluate("document.querySelector('main') && !document.body.innerText.includes('请在 SnapGet Android App')")), "connected DOM bridge");
}

async function appForeground() {
  await until(() => /(?:topResumedActivity|mResumedActivity).*?io\.dcloud\.PandoraEntryActivity/.test(
    shell("dumpsys", "activity", "activities")), "DCloud activity foreground");
}

async function cdp(method, params = {}) {
  const id = ++requestId;
  return new Promise((resolveRequest, reject) => {
    const timer = setTimeout(() => { pending.delete(id); reject(new Error(`CDP timeout: ${method}`)); }, 35_000);
    pending.set(id, { resolve: resolveRequest, reject, timer });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const result = await cdp("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text + ": " + result.exceptionDetails.exception?.description);
  return result.result.value;
}

function hierarchy() {
  shell("uiautomator", "dump", "/sdcard/snapget-app-test.xml");
  return shell("cat", "/sdcard/snapget-app-test.xml");
}
function nodes(xml) {
  return [...xml.matchAll(/<node\b([^>]+)>/g)].map(match => Object.fromEntries(
    [...match[1].matchAll(/([\w-]+)="([^"]*)"/g)].map(attribute => [attribute[1],
      attribute[2].replaceAll("&quot;", '"').replaceAll("&apos;", "'").replaceAll("&amp;", "&")
        .replace(/[\uE000-\uF8FF]/g, "").trim()])
  ));
}
function tapNode(node) {
  const bounds = /\[(\d+),(\d+)\]\[(\d+),(\d+)\]/.exec(node.bounds);
  if (!bounds || bounds[2] === bounds[4]) return false;
  shell("input", "tap", (Number(bounds[1]) + Number(bounds[3])) / 2, (Number(bounds[2]) + Number(bounds[4])) / 2);
  return true;
}
async function body() {
  return release ? nodes(hierarchy()).map(node => node.text).filter(Boolean).join("\n") : evaluate("document.body.innerText");
}
async function click(text) {
  if (release) {
    for (const direction of ["none", "up", "down", "down"]) {
      if (direction !== "none") shell("input", "swipe", 500, direction === "up" ? 500 : 1900, 500, direction === "up" ? 1900 : 500, 350);
      const node = nodes(hierarchy()).find(item => (item.text === text || item["content-desc"] === text) && item.clickable === "true" && item.enabled === "true");
      if (node && tapNode(node)) return;
    }
    throw new Error(`Visible enabled control: ${text}`);
  }
  await until(() => evaluate(`(() => {
    const button = [...document.querySelectorAll('button')].find(item => item.textContent.trim() === ${JSON.stringify(text)} || item.getAttribute('aria-label') === ${JSON.stringify(text)});
    if (!button || button.disabled) return false; button.click(); return true;
  })()`), `Enabled button: ${text}`);
}
async function fill(selector, value) {
  await evaluate(`(() => { const input = document.querySelector(${JSON.stringify(selector)});
    input.value = ${JSON.stringify(value)}; input.dispatchEvent(new Event('input', {bubbles:true}));
    input.dispatchEvent(new Event('change', {bubbles:true})); })()`);
}
async function record(name) {
  writeFileSync(join(directory, `${name}.txt`), await body());
  if (release) {
    shell("screencap", "-p", capturePath);
    adb("pull", capturePath, join(directory, `${name}.png`));
  } else {
    const capture = await cdp("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(directory, `${name}.png`), Buffer.from(capture.data, "base64"));
  }
  evidence.push(name);
  console.log(`PASS ${name}`);
}
async function finish() {
  if ((await body()).includes("完成并返回")) await click("完成并返回");
  await until(async () => {
    const text = await body();
    return text.includes("发送到电脑") && !text.includes("完成并返回");
  }, "return home");
}
async function closeChooser() {
  await until(() => /(?:topResumedActivity|mResumedActivity).*?(?:ChooserActivity|ResolverActivity)/.test(
    shell("dumpsys", "activity", "activities")), "system chooser foreground");
  let lastBack = 0;
  await until(() => {
    const activities = shell("dumpsys", "activity", "activities");
    if (/(?:topResumedActivity|mResumedActivity).*?net\.boldman\.snapget/.test(activities)) return true;
    if (Date.now() - lastBack > 4000 &&
      /(?:topResumedActivity|mResumedActivity).*?(?:ChooserActivity|ResolverActivity)/.test(activities)) {
      shell("input", "swipe", 5, 1200, 450, 1200, 400);
      lastBack = Date.now();
    }
    return false;
  }, "return from chooser");
}

async function cameraChecks() {
  shell("am", "force-stop", packageName);
  shell("pm", "revoke", packageName, "android.permission.CAMERA");
  shell("pm", "clear-permission-flags", packageName, "android.permission.CAMERA", "user-set", "user-fixed");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  if (!release) await connect();
  await until(async () => (await body()).includes("扫描二维码"), "camera test home", 45_000);
  await click("扫描二维码");
  const denied = await until(() => nodes(hierarchy()).find(node =>
    node["resource-id"].endsWith(":id/permission_deny_button")), "camera permission request");
  assert.ok(tapNode(denied));
  await until(async () => (await body()).includes("相机权限未开启"), "camera denial feedback");
  await record("camera-denied");
  await click("扫描二维码");
  const allowed = await until(() => nodes(hierarchy()).find(node =>
    node["resource-id"].endsWith(":id/permission_allow_foreground_only_button")), "request camera again");
  assert.ok(tapNode(allowed));
  await until(() => hierarchy().includes('text="Scan code"'), "native scanner");
  await until(() => /Active Camera Clients:\s*\[\s*\([^)]*Client Package Name: net\.boldman\.snapget/.test(
    shell("dumpsys", "media.camera")), "camera opened by SnapGet");
  shell("screencap", "-p", capturePath);
  adb("pull", capturePath, join(directory, "camera-preview.png"));
  evidence.push("camera-preview");
  console.log("PASS camera-preview");
  shell("input", "keyevent", "BACK");
  await until(async () => (await body()).includes("二维码扫描已取消"), "scanner cancellation");
  await record("camera-canceled");
}

async function selectSource(text) {
  await click("选择内容");
  await sourceSheetVisible();
  await click(text);
}

async function sourceSheetVisible() {
  await until(async () => {
    if (release) {
      const visible = nodes(hierarchy());
      return ["从相册选照片", "从文件 App 选文件", "粘贴剪贴板内容"].every(text =>
        visible.some(node => node.text === text));
    }
    return evaluate(`(() => {
      const items = [...document.querySelectorAll('.van-action-sheet__item')];
      return items.length === 3 && items.every(item => item.getBoundingClientRect().bottom <= innerHeight);
    })()`);
  }, "three visible input sources");
}

async function inputReady() {
  await appForeground();
  if (!release) await until(() => evaluate("!document.querySelector('section[aria-label=\"发送到电脑\"] button').disabled"), "input ready");
}

async function photoPreview(filename) {
  await until(async () => (await body()).includes(filename ?? "1 张图片"), "image preview");
  if (!release) await until(() => evaluate("[...document.querySelectorAll('.outbound-files img')].some(image => image.complete && image.naturalWidth > 0)"), "image thumbnail");
}

async function systemTap(text) {
  const target = await until(() => nodes(hierarchy()).find(node =>
    node.text === text || node["content-desc"] === text), `system control ${text}`);
  assert.ok(tapNode(target));
}

async function selectComputer(name = selectedComputerName) {
  if (!release) assert.ok(await evaluate("!!document.querySelector('input[name=payload]:checked')"), "Content must be selected automatically");
  await click("重新搜索电脑");
  if (release) {
    await until(async () => {
      const text = await body();
      return text.includes(`${name} ·`) && !text.includes("正在搜索局域网中的电脑");
    }, "settled rediscovery for selected input");
    await click(`${name} · 10.0.2.2、10.0.2.16`);
  } else {
    await until(() => evaluate(`!![...document.querySelectorAll('.choice')].find(item => item.textContent.includes(${JSON.stringify(name)}))`), "rediscovery for selected input");
    await evaluate(`[...document.querySelectorAll('.choice')].find(item => item.textContent.includes(${JSON.stringify(name)})).querySelector('input').click()`);
  }
}

async function sendSelected() {
  await selectComputer();
  await click("发送到选中的电脑");
  await until(async () => (await body()).includes("分享完成"), "selected content delivered");
}

async function featureChecks(control) {
  const featureState = async mode => (await fetch(mode ? `${control}/features/${mode}` : control)).json();
  async function stage(mixed = false) {
    shell("am", "start", "-n", fixtureComponent, "--ez", mixed ? "mixed" : "file", "true");
    await appForeground();
    await until(async () => (await body()).includes("host-test.pdf"), "file feature preview");
    if (mixed) await until(async () => (await body()).includes("2 个文件"), "mixed feature preview");
  }
  async function blocked(mode, mixed = false, suffix = "") {
    await stage(mixed);
    const before = await featureState(mode);
    await selectComputer();
    await click("发送到选中的电脑");
    await until(async () => (await body()).includes(["old", "old405", "unsupported"].includes(mode)
      ? "请更新电脑端软件后重试" : "请检查连接后重试"), `feature query ${mode}`);
    const after = await featureState();
    assert.equal(after.featureQueries, before.featureQueries + 1);
    assert.equal(after.handshakes, before.handshakes, "Blocked files must not pair");
    assert.equal(after.uploadRequests, before.uploadRequests, "Blocked files must not call any upload endpoint");
    assert.deepEqual(after.uploads, before.uploads, "Block the entire batch before uploading images or files");
    assert.ok((await body()).includes("SnapGet host test"), "Include target computer name");
    await record(`feature-${mode}-${mixed ? "mixed" : "file"}${suffix}`);
    return after;
  }
  async function retained() {
    await click("返回选择电脑");
    await until(async () => (await body()).includes("host-test.pdf"), "keep file preview after blocking");
    if (!release) {
      assert.ok(await evaluate("!!document.querySelector('input[name=payload]:checked')"), "Retain payload selection");
      assert.ok(await evaluate("!!document.querySelector('input[name=device]:checked')"), "Retain computer selection");
    }
  }
  async function confirmFixturePin() {
    await until(async () => (await body()).includes("输入电脑上显示的四位 PIN"), "file first pairing");
    const state = await featureState();
    if (release) {
      const input = nodes(hierarchy()).find(node => node["resource-id"] === "pin");
      assert.ok(input && tapNode(input));
      shell("input", "text", state.pin);
      shell("input", "keyevent", "BACK");
    } else await fill("#pin", state.pin);
    await click("确认并发送");
    await until(async () => (await body()).includes("分享完成"), "file send after feature upgrade");
  }

  await click("设置");
  if (release) {
    const entries = nodes(hierarchy());
    const peer = entries.findIndex(node => node.text === "00000000-0000-4000-8000-000000000001");
    const remove = entries.slice(peer + 1).find(node => node.text === "删除本地信任");
    assert.ok(peer >= 0 && remove && tapNode(remove));
  } else await evaluate(`(() => {
    const peer = [...document.querySelectorAll('article')].find(item => item.textContent.includes('00000000-0000-4000-8000-000000000001'));
    peer.querySelector('button').click();
  })()`);
  await click("返回");
  await blocked("old");
  await retained();
  await click("移除");
  await blocked("old405");
  await retained();
  await click("移除");
  await blocked("unsupported", true, "-untrusted");
  await retained();
  await click("移除");
  await blocked("error");
  const beforeRetry = await featureState("supported");
  await click("重试");
  await confirmFixturePin();
  assert.equal((await featureState()).featureQueries, beforeRetry.featureQueries + 1, "Retry must query again");
  await record("feature-retry-after-upgrade");
  await finish();

  await blocked("invalid");
  const beforeTrustedRetry = await featureState("supported");
  await click("重试");
  await until(async () => (await body()).includes("分享完成"), "trusted file retry after query failure");
  const afterTrustedRetry = await featureState();
  assert.equal(afterTrustedRetry.featureQueries, beforeTrustedRetry.featureQueries + 1);
  assert.equal(afterTrustedRetry.handshakes, beforeTrustedRetry.handshakes);
  await record("feature-trusted-retry");
  await finish();
  await blocked("unsupported", true, "-trusted");
  await retained();
  const switched = await featureState("supported");
  shell("am", "start", "-n", fixtureComponent, "--ei", "httpPort", switched.httpPort,
    "--ei", "tlsPort", switched.tlsPort, "--es", "host", "10.0.2.2", "--es", "deviceName", "SnapGet alternate test");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await selectComputer("SnapGet alternate test");
  await click("发送到选中的电脑");
  await confirmFixturePin();
  assert.equal((await featureState()).featureQueries, switched.featureQueries + 1, "Switching computers must query anew");
  await record("feature-retained-mixed-switch-computer");
  await finish();
  selectedComputerName = "SnapGet alternate test";

  await stage();
  await featureState("delayed");
  await selectComputer();
  const beforeCancel = await featureState();
  await click("发送到选中的电脑");
  await until(async () => (await body()).includes("正在确认电脑功能"), "visible feature checking phase");
  await click("取消分享");
  await click("确认");
  await until(async () => (await body()).includes("分享已取消"), "cancel feature query");
  await featureState("supported");
  await pause(1500);
  assert.ok((await body()).includes("分享已取消"), "Late success must not restart a canceled send");
  const afterCancel = await featureState();
  assert.equal(afterCancel.handshakes, beforeCancel.handshakes);
  assert.equal(afterCancel.uploadRequests, beforeCancel.uploadRequests);
  assert.deepEqual(afterCancel.uploads, beforeCancel.uploads);
  await record("feature-canceled-late-response");
  await finish();
  await until(async () => (await body()).includes("host-test.pdf"), "canceled query retains content");
  await click("移除");

  await featureState("old");
  const beforeLegacy = await featureState();
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.SEND",
    "-t", "text/plain", "--es", "android.intent.extra.TEXT", "Legacy desktop feature compatibility");
  await appForeground();
  await until(async () => (await body()).includes("Legacy desktop feature compatibility"), "legacy text preview");
  await sendSelected();
  await finish();
  shell("am", "start", "-n", fixtureComponent, "--ei", "images", 1);
  await appForeground();
  await photoPreview("host-test.png");
  await sendSelected();
  assert.equal((await featureState()).featureQueries, beforeLegacy.featureQueries, "Legacy text and images must skip querying");
  await record("feature-old-pc-text-and-image");
  await finish();
  await featureState("supported");
}

async function inputChecks(control) {
  shell("am", "force-stop", packageName);
  shell("am", "start", "-n", fixtureComponent, "--ez", "file", "true");
  if (release) await appForeground();
  else await connect();
  await until(async () => (await body()).includes("host-test.pdf"), "cold ordinary file auto-fill");
  if (!release) assert.equal(await evaluate("document.querySelectorAll('.outbound-files img').length"), 0);
  await record("cold-file-preview");
  await sendSelected();
  assert.equal(readFileSync(join(directory, "uploads/host-test.pdf"), "utf8"), "%PDF-1.4\nSnapGet ordinary file\n%%EOF");
  await record("cold-file-preview-and-send");
  await finish();

  await click("选择内容");
  await sourceSheetVisible();
  await record("input-source-sheet");
  shell("input", "keyevent", "BACK");
  await until(async () => release ? !nodes(hierarchy()).some(node => node.text === "粘贴剪贴板内容")
    : evaluate("!document.querySelector('.van-action-sheet') || getComputedStyle(document.querySelector('.van-action-sheet')).display === 'none'"), "Back dismisses source sheet");
  await appForeground();
  await record("input-source-sheet-back");

  shell("am", "start", "-n", fixtureComponent, "--es", "clipboard", "");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await selectSource("粘贴剪贴板内容");
  await until(async () => (await body()).includes("没有可发送的内容"), "empty clipboard feedback");
  await record("clipboard-empty");
  await click("知道了");
  for (const text of ["SnapGet clipboard 中文", "https://example.com/clipboard"]) {
    shell("am", "start", "-n", fixtureComponent, "--es", "clipboard", text);
    shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
    await appForeground();
    await selectSource("粘贴剪贴板内容");
    await until(async () => (await body()).includes(text), "clipboard preview");
    if (!release) assert.ok(await evaluate("!!document.querySelector('input[name=payload]:checked')"));
    if (text.startsWith("https:")) {
      await record("clipboard-link-as-text");
      await click("移除");
    } else {
      await sendSelected();
      assert.ok(readFileSync(join(directory, "clipboard.ndjson"), "utf8").includes(text));
      await record("clipboard-text-send");
      await finish();
    }
  }
  shell("am", "start", "-n", fixtureComponent, "--ez", "clipboardImage", "true");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await selectSource("粘贴剪贴板内容");
  await photoPreview("host-test.png");
  await record("clipboard-image-preview");
  await click("移除");

  shell("am", "start", "-n", fixtureComponent, "--ez", "seedPicker", "true");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await selectSource("从文件 App 选文件");
  await until(() => hierarchy().includes("com.google.android.documentsui"), "system document picker");
  shell("input", "keyevent", "BACK");
  await inputReady();
  if (!release) assert.equal(await evaluate("document.querySelectorAll('.outbound').length"), 0);
  await record("file-picker-canceled");
  await selectSource("从文件 App 选文件");
  await systemTap("snapget-picker-file.txt");
  await appForeground();
  await until(async () => (await body()).includes("SnapGet file picker 中文"), "document preview after picking");
  await record("file-picker-preview");
  const before = await (await fetch(`${control}/features/old`)).json();
  await selectComputer();
  await click("发送到选中的电脑");
  await until(async () => (await body()).includes("请更新电脑端软件后重试"), "card picker file compatibility");
  const blocked = await (await fetch(control)).json();
  assert.equal(blocked.handshakes, before.handshakes);
  assert.equal(blocked.uploadRequests, before.uploadRequests);
  assert.deepEqual(blocked.uploads, before.uploads);
  await record("feature-card-file-blocked");
  await click("返回选择电脑");
  await until(async () => (await body()).includes("SnapGet file picker 中文"), "card file preview retained");
  await fetch(`${control}/features/supported`);
  await sendSelected();
  assert.equal(readFileSync(join(directory, "uploads/snapget-picker-file.txt"), "utf8"), "SnapGet file picker 中文");
  await record("file-picker-preview-and-send");
  await finish();

  await selectSource("从相册选照片");
  await until(() => /photo_picker_base|PhotoPicker/.test(hierarchy()), "system photo picker");
  shell("input", "keyevent", "BACK");
  await inputReady();
  await record("photo-picker-canceled");
  await selectSource("从相册选照片");
  const photo = await until(() => nodes(hierarchy()).find(node =>
    node["resource-id"].endsWith(":id/icon_thumbnail")), "seeded gallery photo");
  assert.ok(tapNode(photo));
  const add = await until(() => nodes(hierarchy()).find(node => /^Add|^添加/.test(node.text)), "photo picker confirmation");
  assert.ok(tapNode(add));
  await appForeground();
  await photoPreview();
  await record("photo-picker-preview");
  const previousUploads = new Set(readdirSync(join(directory, "uploads")));
  await sendSelected();
  const uploadedPhotos = readdirSync(join(directory, "uploads")).filter(filename => !previousUploads.has(filename));
  assert.equal(uploadedPhotos.length, 1);
  const selectedBytes = readFileSync(join(directory, "uploads", uploadedPhotos[0]));
  const fixtureBytes = readFileSync(join(directory, "pixel.png"));
  assert.equal(selectedBytes.length, fixtureBytes.length, "Pick the seeded gallery fixture");
  assert.equal(Buffer.compare(selectedBytes, fixtureBytes), 0, "Preserve the selected photo bytes");
  await record("photo-picker-preview-and-send");
  await finish();
}

function shareUrl(state, kind, ports) {
  const link = new URL("https://dl.boldman.net/share");
  const details = state.links[kind];
  link.search = new URLSearchParams({ ips: "10.0.2.2", p: String(ports[0]), sp: String(ports[1]),
    sid: details.sessionId, opt: details.optCode, did: state.deviceId }).toString();
  return link.toString();
}

async function releaseChecks(ports, control) {
  await until(async () => (await body()).includes("SnapGet cold system share 中文"), "release bridge and cold SEND", 45_000);
  assert.ok(!(await body()).includes("已信任的电脑"), "Trust management belongs in settings");
  assert.ok(!(await body()).includes("或粘贴 SnapGet 分享链接"), "Remove the manual receive link input");
  await click("设置");
  const existing = nodes(hierarchy());
  const peerIndex = existing.findIndex(node => node.text === "00000000-0000-4000-8000-000000000001");
  if (peerIndex >= 0) {
    const remove = existing.slice(peerIndex + 1).find(node => node.text === "删除本地信任");
    assert.ok(remove && tapNode(remove), "remove only the previous fixture trust");
  }
  await record("release-settings");
  shell("input", "keyevent", "BACK");
  await until(async () => (await body()).includes("发送到电脑"), "Android Back returns from settings");
  await record("release-cold-send");
  shell("am", "start", "-n", fixtureComponent, "--ei", "httpPort", ports[0],
    "--ei", "tlsPort", ports[1], "--es", "host", "10.0.2.2");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await click("重新搜索电脑");
  await until(async () => {
    const text = await body();
    return text.includes("SnapGet host test ·") && !text.includes("正在搜索局域网中的电脑");
  }, "settled release NSD");
  await click("SnapGet host test · 10.0.2.2、10.0.2.16");
  await click("发送到选中的电脑");
  await until(async () => (await body()).includes("输入电脑上显示的四位 PIN"), "release PIN");
  const state = await (await fetch(control)).json();
  const input = nodes(hierarchy()).find(node => node["resource-id"] === "pin");
  assert.ok(input && tapNode(input), "release PIN field");
  shell("input", "text", state.pin);
  shell("input", "keyevent", "BACK");
  await click("确认并发送");
  await until(async () => (await body()).includes("分享完成"), "release signed text transfer");
  assert.ok(readFileSync(join(directory, "clipboard.ndjson"), "utf8").includes("SnapGet cold system share 中文"));
  await record("release-pin-send");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.SEND",
    "-t", "text/plain", "--es", "android.intent.extra.TEXT", "SnapGet warm share after completion");
  await appForeground();
  await until(async () => {
    const text = await body();
    return text.includes("SnapGet warm share after completion") && !text.includes("完成并返回");
  }, "release new system share leaves completed page");
  await sendSelected();
  assert.ok(readFileSync(join(directory, "clipboard.ndjson"), "utf8").includes("SnapGet warm share after completion"));
  await record("release-send-after-completion");
  await finish();
  await inputChecks(control);
  await featureChecks(control);
  for (const kind of ["text", "image", "mixed"]) {
    const state = await (await fetch(`${control}/refresh/${kind}`)).json();
    shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.VIEW", "-d", shareUrl(state, kind, ports));
    await appForeground();
    await click("领取");
    await until(async () => (await body()).includes("分享完成"), `release receive ${kind}`);
    if (kind === "text") await click("复制");
    await record(`release-receive-${kind}`);
    await click("分享此项");
    await closeChooser();
    await finish();
  }
}

try {
  adb("get-state");
  if (release) assert.ok(!/\bflags=\[[^\]]*\bDEBUGGABLE\b/.test(shell("dumpsys", "package", packageName)),
    "Install the release APK or AAB splits before running --release");
  assert.ok(shell("cmd", "wifi", "status").includes("Wifi is connected"),
    "Connect the emulator to AndroidWifi before testing DNS-SD");
  run(join(native, "gradlew"), ["-PandroidPlatform=true", ":platform:assembleDebugAndroidTest"], native);
  adb("install", "-r", join(native, "platform/build/outputs/apk/androidTest/debug/platform-debug-androidTest.apk"));
  fixture = spawn(process.env.SNAPGET_PC_PYTHON ?? join(repository, ".venv/bin/python"),
    ["mobile/instant-share-uniapp/scripts/pc-transfer-fixture.py", directory, "--listen"],
    { cwd: repository, stdio: ["pipe", "pipe", "pipe"] });
  fixture.stderr.pipe(log);
  const ports = await new Promise((resolvePorts, reject) => {
    const timer = setTimeout(() => reject(new Error("PC fixture startup timed out")), 30_000);
    fixture.once("error", error => { clearTimeout(timer); reject(error); });
    fixture.once("exit", code => { clearTimeout(timer); reject(new Error(`PC fixture exited: ${code}`)); });
    createInterface({ input: fixture.stdout }).on("line", line => {
      const match = /^READY (\d+) (\d+) (\d+)$/.exec(line);
      if (match) { clearTimeout(timer); resolvePorts(match.slice(1).map(Number)); }
    });
  });
  const control = `http://127.0.0.1:${ports[2]}`;
  shell("am", "force-stop", packageName);
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.SEND",
    "-t", "text/plain", "--es", "android.intent.extra.TEXT", "SnapGet cold system share 中文");
  await appForeground();
  if (release) {
    await releaseChecks(ports, control);
  } else {
  await connect();
  await until(async () => (await body()).includes("SnapGet cold system share 中文"), "cold SEND");
  assert.ok(!(await body()).includes("当前分享"), "No active transfer must be present before tests");
  assert.equal(await evaluate("document.querySelector('#share-link')"), null);
  assert.ok(!(await body()).includes("已信任的电脑"), "Trust management belongs in settings");
  await click("设置");
  await until(async () => (await body()).includes("已信任的电脑"), "settings trust list");
  await evaluate(`(() => {
    const peer = [...document.querySelectorAll('article')].find(item => item.textContent.includes('00000000-0000-4000-8000-000000000001'));
    peer?.querySelector('button')?.click();
  })()`);
  await record("settings-trust-list");
  shell("input", "keyevent", "BACK");
  await until(async () => (await body()).includes("发送到电脑"), "Android Back returns from settings");
  assert.ok(await evaluate("!!document.querySelector('input[name=payload]:checked')"), "Settings must preserve selected content");
  await record("cold-send-and-bridge");

  shell("am", "start", "-n", fixtureComponent, "--ei", "httpPort", ports[0],
    "--ei", "tlsPort", ports[1], "--es", "host", "10.0.2.2");
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`);
  await appForeground();
  await click("重新搜索电脑");
  await until(() => evaluate("!!document.querySelector('input[name=device]')"), "system NSD advertisement");
  await evaluate("document.querySelector('input[name=payload]').click();document.querySelector('input[name=device]').click()");
  await click("发送到选中的电脑");
  await until(async () => (await body()).includes("输入电脑上显示的四位 PIN"), "first PIN");
  const state = await (await fetch(control)).json();
  const wrongPin = state.pin === "0000" ? "9999" : "0000";
  await fill("#pin", wrongPin);
  await click("确认并发送");
  await until(async () => (await body()).includes("PIN_MISMATCH_OR_REJECTED"), "wrong PIN rejection");
  await record("wrong-pin");
  await fill("#pin", state.pin);
  await click("确认并发送");
  await until(async () => (await body()).includes("分享完成"), "text delivered");
  assert.ok(readFileSync(join(directory, "clipboard.ndjson"), "utf8").includes("SnapGet cold system share 中文"));
  await record("pin-send");

  for (const count of [1, 2]) {
    shell("am", "start", "-n", fixtureComponent, "--ei", "images", count);
    await appForeground();
    await until(async () => (await body()).includes(`${count} 张图片`), `warm SEND images ${count}`);
    assert.ok(!(await body()).includes("完成并返回"), "A new system share must return from the completed page");
    assert.equal(await evaluate("document.querySelectorAll('input[name=payload]').length"), 1, "The old sent payload must be removed");
    assert.ok(await evaluate("!!document.querySelector('input[name=payload]:checked')"), "Incoming images must auto-fill selected content");
    await until(() => evaluate(`document.querySelectorAll('.outbound-files img').length === ${count} && [...document.querySelectorAll('.outbound-files img')].every(image => image.complete && image.naturalWidth > 0)`), "incoming image thumbnails");
    await click("重新搜索电脑");
    await until(() => evaluate("!!document.querySelector('input[name=device]')"), "rediscovery after system entry");
    await evaluate("document.querySelector('input[name=payload]').click();document.querySelector('input[name=device]').click()");
    await click("发送到选中的电脑");
    await until(async () => (await body()).includes("分享完成"), "trusted image send");
    const received = readdirSync(join(directory, "uploads"));
    assert.equal(received.length, count === 1 ? 1 : 3, "PC received every image once");
    for (const filename of received) assert.deepEqual(readFileSync(join(directory, "uploads", filename)),
      readFileSync(join(directory, "pixel.png")), "PC image bytes");
    await record(`trusted-send-${count}-images`);
    if (count === 2) await finish();
  }
  await inputChecks(control);
  await featureChecks(control);
  for (const kind of ["text", "html", "link", "image", "file", "mixed", "partial"]) {
    const state = await (await fetch(`${control}/refresh/${kind}`)).json();
    const link = shareUrl(state, kind, ports);
    if (kind === "text") {
      shell("am", "force-stop", packageName);
      shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.VIEW", "-d", link.toString());
      await connect();
      await until(async () => (await body()).includes("收到电脑分享链接"), "cold VIEW");
      await click("领取");
    } else {
      shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.VIEW", "-d", link.toString());
      await appForeground();
      await click("领取");
    }
    if (kind === "partial") {
      await until(async () => (await body()).includes("部分内容接收失败"), "partial receive");
      assert.ok((await body()).includes("已完成 1 / 2 项"), "Keep the successful item");
      await record("partial-receive");
      await fetch(`${control}/restore/partial`);
      await click("重试此项");
      await until(async () => (await body()).includes("Stash expired or source file unavailable"), "PC rejects permanently missing source");
      assert.ok((await body()).includes("已完成 1 / 2 项"), "A failed retry preserves the successful item");
      await record("partial-retry-rejected");
      await click("分享此项");
      await closeChooser();
      await finish();
      continue;
    }
    await until(async () => (await body()).includes("分享完成"), `receive ${kind}`);
    assert.equal(await evaluate("document.querySelectorAll('.results > li').length"), ["mixed", "partial"].includes(kind) ? 2 : 1);
    if (["text", "html", "link"].includes(kind)) await click("复制");
    if (kind === "html") {
      assert.equal(await evaluate("document.querySelector('iframe').getAttribute('sandbox')"), "");
    }
    if (kind === "image" || kind === "mixed") {
      await click("预览图片");
      await until(() => evaluate("[...document.querySelectorAll('.results img')].some(image => image.complete && image.naturalWidth > 0)"), "content URI image preview");
    }
    await record(`receive-${kind}`);
    await click("分享此项");
    await closeChooser();
    await finish();
  }
  await click("设置");
  await click("删除本地信任");
  await until(async () => (await body()).includes("首次发送时输入电脑显示的 PIN"), "trust removal");
  await record("trust-removed");
  await click("返回");
  const canceledLink = new URL("https://dl.boldman.net/share");
  canceledLink.search = new URLSearchParams({ ips: "192.0.2.1", p: "1", sp: "1", sid: "cancel-host-test", opt: "123456" });
  shell("am", "start", "-n", `${packageName}/.SnapGetEntry`, "-a", "android.intent.action.VIEW", "-d", canceledLink.toString());
  await appForeground();
  await click("领取");
  await until(async () => (await body()).includes("正在连接电脑"), "pending transfer");
  await click("取消分享");
  await until(() => evaluate("!!document.querySelector('.van-dialog__confirm')"), "cancel confirmation");
  await click("确认");
  await until(async () => (await body()).includes("分享已取消"), "cancel live transfer");
  await record("cancel-transfer");
  await finish();
  }
  await cameraChecks();
  writeFileSync(join(directory, "result.json"), JSON.stringify({
    passed: evidence, serial, transport: "emulator host 10.0.2.2, no ADB reverse",
    discovery: "Android system DNS-SD test advertiser; external LAN multicast and physical camera require separate checks",
  }, null, 2));
  console.log(`完整 App 验证记录：${directory}`);
} catch (error) {
  console.error(error);
  try { writeFileSync(join(directory, "failure.txt"), await body()); } catch {}
  try {
    writeFileSync(join(directory, "failure.xml"), hierarchy());
    shell("screencap", "-p", capturePath);
    adb("pull", capturePath, join(directory, "failure.png"));
  } catch {}
  process.exitCode = 1;
} finally {
  try { shell("am", "start", "-n", fixtureComponent, "--ez", "cleanupPicker", "true"); } catch {}
  socket?.close();
  for (const request of pending.values()) clearTimeout(request.timer);
  if (debugPort) try { adb("forward", "--remove", `tcp:${debugPort}`); } catch {}
  try { shell("am", "force-stop", "net.boldman.snapget.platform.test"); } catch {}
  if (fixture?.pid && fixture.exitCode === null && fixture.signalCode === null) {
    const exited = new Promise(resolveExit => fixture.once("exit", resolveExit));
    fixture.stdin.end("\n");
    const terminate = setTimeout(() => fixture.kill("SIGTERM"), 15_000);
    const force = setTimeout(() => fixture.kill("SIGKILL"), 20_000);
    await exited;
    clearTimeout(terminate);
    clearTimeout(force);
  }
  log.end();
}
