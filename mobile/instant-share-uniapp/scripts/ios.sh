#!/usr/bin/env bash
# Purpose: Build, sign and export the standalone iOS app with its shared offline UI.
# Author: GPT-5 (Codex)
# Created: 2026-12-09
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
action="${1:-simulator}"
shift || true
ios_dir="$project_dir/native/ios"
build_dir="${SNAPGET_IOS_BUILD_DIR:-$ios_dir/build}"
mkdir -p "$build_dir"

prepare() {
  pnpm --filter @snapget/ui build
  node --input-type=module - "$project_dir" <<'NODE'
import { cp, mkdir, rm } from "node:fs/promises";
import { resolve } from "node:path";
const root = process.argv[2];
const target = resolve(root, "native/ios/WebUI");
await rm(target, { recursive: true, force: true });
await cp(resolve(root, "dist/ui"), target, { recursive: true });
await mkdir(resolve(target, "licenses"));
for (const [name, path] of [
  ["Vant", "apps/ui/node_modules/vant/LICENSE"],
  ["DM-Sans", "packages/theme/node_modules/@fontsource-variable/dm-sans/LICENSE"],
  ["JetBrains-Mono", "packages/theme/node_modules/@fontsource-variable/jetbrains-mono/LICENSE"],
]) await cp(resolve(root, path), resolve(target, "licenses", name + ".txt"));
NODE
}

args=(-project "$ios_dir/SnapGet.xcodeproj" -scheme SnapGet
  -derivedDataPath "$build_dir/derived-data" -skipMacroValidation)
if [[ -n "${SNAPGET_IOS_SOURCE_PACKAGES:-}" ]]; then
  args+=(-clonedSourcePackagesDirPath "$SNAPGET_IOS_SOURCE_PACKAGES")
fi
case "$action" in
  prepare) prepare ;;
  simulator)
    prepare
    xcodebuild "${args[@]}" -configuration Debug -destination 'generic/platform=iOS Simulator' \
      CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Automatic "$@" build
    ;;
  device)
    prepare
    xcodebuild "${args[@]}" -configuration Debug -destination 'generic/platform=iOS' "$@" build
    ;;
  archive)
    prepare
    xcodebuild "${args[@]}" -configuration Release -destination 'generic/platform=iOS' \
      -archivePath "$build_dir/SnapGet.xcarchive" "$@" archive
    ;;
  export)
    archive="$build_dir/SnapGet.xcarchive"
    if [[ ! -d "$archive" ]]; then
      printf 'Archive missing. Run pnpm package:ios archive first.\n' >&2
      exit 1
    fi
    options="${SNAPGET_IOS_EXPORT_OPTIONS:-$build_dir/ExportOptions.plist}"
    if [[ -z "${SNAPGET_IOS_EXPORT_OPTIONS:-}" ]]; then
      python3 - "$options" "${SNAPGET_IOS_EXPORT_METHOD:-app-store-connect}" <<'PY'
import plistlib
import sys
with open(sys.argv[1], "wb") as output:
    plistlib.dump({
        "method": sys.argv[2], "destination": "export", "signingStyle": "manual",
        "teamID": "ZU6V838VRQ", "signingCertificate": "Apple Distribution",
        "provisioningProfiles": {
            "net.boldman.instant-share": "snap-get production",
            "net.boldman.instant-share.ShareExtension": "snap-get extension production",
        },
        "stripSwiftSymbols": True,
    }, output)
PY
    fi
    xcodebuild -exportArchive -archivePath "$archive" -exportOptionsPlist "$options" \
      -exportPath "$build_dir/ipa" "$@"
    ;;
  *)
    printf 'Usage: ios.sh [prepare|simulator|device|archive|export] [xcodebuild options]\n' >&2
    exit 2
    ;;
esac
