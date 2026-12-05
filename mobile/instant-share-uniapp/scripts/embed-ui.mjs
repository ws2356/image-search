/**
 * Purpose: Embed browser assets and the official WebView SDK without a runtime CDN dependency.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";

const project = resolve(import.meta.dirname, "..");
const sdk = resolve(project, "vendor/uni.webview.1.5.8.js");
const target = resolve(project, "apps/mobile/src/hybrid/html");
await rm(target, { recursive: true, force: true });
await mkdir(target, { recursive: true });
await cp(resolve(project, "dist/ui"), target, { recursive: true });
await cp(sdk, resolve(target, "uni.webview.js"));
const licenses = resolve(target, "licenses");
await mkdir(licenses);
for (const [name, source] of [
  ["Vant", "apps/ui/node_modules/vant/LICENSE"],
  ["DM-Sans", "packages/theme/node_modules/@fontsource-variable/dm-sans/LICENSE"],
  ["JetBrains-Mono", "packages/theme/node_modules/@fontsource-variable/jetbrains-mono/LICENSE"],
]) {
  await cp(resolve(project, source), resolve(licenses, `${name}.txt`));
}
const html = await readFile(resolve(target, "index.html"), "utf8");
await writeFile(resolve(target, "index.html"), html.replace("</body>", '<script src="./uni.webview.js"></script></body>'));
console.log(`Embedded offline UI and official WebView SDK into ${dirname(target)}`);
