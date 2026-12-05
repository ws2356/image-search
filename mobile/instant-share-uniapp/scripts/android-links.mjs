/*
 * Purpose: Produce website association data from the same signing identity used by local Android packages.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const project = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const manifest = JSON.parse(readFileSync(join(project, "apps/mobile/src/manifest.json"), "utf8"));
try {
  const args = process.argv.slice(2);
  if (args.length > 1 || args.length && args[0] !== "--check") throw new Error("Usage: pnpm android:links [--check]");
  const signing = spawnSync("node", ["scripts/android-signing.mjs", "info"], { cwd: project, encoding: "utf8" });
  if (signing.status !== 0) throw new Error(signing.stderr || "Cannot inspect project signing identity");
  const fingerprint = signing.stdout.match(/SHA256: ([A-F0-9:]+)/)?.[1];
  if (!fingerprint) throw new Error("Missing signing SHA256 fingerprint");
  const target = {
    namespace: "android_app",
    package_name: manifest["app-plus"].distribute.android.packagename,
    sha256_cert_fingerprints: [fingerprint],
  };
  const statements = [{ relation: ["delegate_permission/common.handle_all_urls"], target }];
  const directory = join(project, "dist/website/.well-known");
  mkdirSync(directory, { recursive: true });
  writeFileSync(join(directory, "assetlinks.json"), JSON.stringify(statements, null, 2) + "\n");
  console.log(`站点关联文件：${join(directory, "assetlinks.json")}`);
  if (args[0] === "--check") {
    const response = await fetch("https://dl.boldman.net/.well-known/assetlinks.json",
      { redirect: "manual", signal: AbortSignal.timeout(20_000) });
    if (response.status !== 200) throw new Error(`关联文件必须直接返回 200；实际 HTTP ${response.status}${response.headers.get("location") ? "，发生重定向" : ""}。`);
    const live = await response.json();
    const found = Array.isArray(live) && live.some(statement =>
      statement.relation?.includes("delegate_permission/common.handle_all_urls") &&
      statement.target?.namespace === target.namespace &&
      statement.target?.package_name === target.package_name &&
      statement.target?.sha256_cert_fingerprints?.some(value => value.toUpperCase() === fingerprint));
    if (!found) throw new Error("站点关联文件未包含当前包名及本地签名 SHA256。");
    console.log("App Links 站点关联内容匹配。仍需在设备执行域名验证。");
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
