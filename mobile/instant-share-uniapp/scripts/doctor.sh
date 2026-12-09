#!/usr/bin/env bash
# Purpose: Report available build prerequisites and actionable native configuration gaps.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -uo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${1:-android-offline}"
local_config="$project_dir/.env.local"
if [[ -f "$local_config" ]]; then
  while IFS='=' read -r config_name config_value; do
    config_value="${config_value%$'\r'}"
    case "$config_name" in
      DCLOUD_APP_KEY|DCLOUD_ANDROID_SDK|DCLOUD_ANDROID_LIBS|DCLOUD_PROPERTIES_XML|HBUILDERX_CLI|ANDROID_HOME|ANDROID_SDK_ROOT|SNAPGET_ANDROID_SIGNING_DIR)
        if [[ -z "${!config_name:-}" ]]; then
          printf -v "$config_name" '%s' "$config_value"
          export "$config_name"
        fi
        ;;
    esac
  done < "$local_config"
fi
case "$mode" in
  resources|android-offline|android-cloud|ios) ;;
  *)
    printf 'Usage: doctor.sh [resources|android-offline|android-cloud|ios]\n' >&2
    exit 2
    ;;
esac
failed=0
check_command() {
  if command -v "$1" >/dev/null 2>&1; then
    printf 'OK   %s\n' "$1"
  else
    printf 'MISS %s\n' "$1"
    failed=1
  fi
}
check_config() {
  if [[ -n "${!1:-}" ]]; then
    printf 'OK   %s configured\n' "$1"
  else
    printf 'MISS Set %s for %s packaging.\n' "$1" "$mode"
    failed=1
  fi
}
printf 'INFO Checking %s prerequisites; this does not build or validate an installable package.\n' "$mode"
check_command node
check_command pnpm
if [[ "$mode" == ios ]]; then
  check_command xcodebuild
  check_command xcrun
  check_command python3
  xcode_developer="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
  if [[ -d "$xcode_developer/Platforms/iPhoneOS.platform" ]]; then
    printf 'OK   Full Xcode with iOS SDK\n'
  else
    printf 'MISS Install full Xcode and set DEVELOPER_DIR.\n'
    failed=1
  fi
  if [[ -d "$project_dir/../ios-packages/Common" ]]; then
    printf 'OK   Shared iOS identity package\n'
  else
    printf 'MISS Restore mobile/ios-packages/Common from this repository.\n'
    failed=1
  fi
  printf 'INFO Simulator execution needs an installed iOS runtime; simulator compilation does not.\n'
  printf 'INFO Device builds use installed Apple Development identity and snap-get development / snap-get extension development profiles.\n'
  printf 'INFO Archives use Apple Distribution identity and snap-get production / snap-get extension production profiles.\n'
elif [[ "$mode" != resources ]]; then
  if [[ -n "${HBUILDERX_CLI:-}" && -x "$HBUILDERX_CLI" ]]; then
    printf 'OK   HBUILDERX_CLI\n'
  else
    printf 'INFO Set HBUILDERX_CLI to HBuilderX executable cli for IDE device running/packaging.\n'
  fi
  if ! node - "$project_dir/apps/mobile/src/manifest.json" <<'NODE'
const fs = require('node:fs');
const manifest = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const appId = manifest.appid;
const packageName = manifest['app-plus']?.distribute?.android?.packagename;
if (!appId || !packageName) {
  console.error('MISS Configure the DCloud AppID and Android package name in manifest.json.');
  process.exit(1);
}
if (process.env.DCLOUD_APP_ID && process.env.DCLOUD_APP_ID !== appId) {
  console.error('MISS DCLOUD_APP_ID conflicts with manifest.json; use the project AppID.');
  process.exit(1);
}
console.log(`OK   DCloud AppID ${appId}`);
console.log(`OK   Android package ${packageName}`);
NODE
  then
    failed=1
  fi
fi
if [[ "$mode" == android-offline ]]; then
  check_command java
  check_command adb
  check_command emulator
  if command -v emulator >/dev/null 2>&1; then emulator -list-avds; fi
  android_sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
  if [[ -n "$android_sdk" && -d "$android_sdk/platforms/android-36" && -d "$android_sdk/build-tools/36.0.0" ]]; then
    printf 'OK   Android SDK 36 and Build Tools 36.0.0\n'
  else
    printf 'MISS Set ANDROID_HOME or ANDROID_SDK_ROOT with Android SDK 36 and Build Tools 36.0.0.\n'
    failed=1
  fi
  if [[ -n "${DCLOUD_ANDROID_SDK:-}" && -d "$DCLOUD_ANDROID_SDK" ]]; then
    printf 'OK   DCLOUD_ANDROID_SDK\n'
  else
    printf 'MISS Set DCLOUD_ANDROID_SDK to an extracted, matching DCloud offline SDK.\n'
    failed=1
  fi
  if [[ -n "${DCLOUD_ANDROID_LIBS:-}" && ! -d "$DCLOUD_ANDROID_LIBS" ]]; then
    printf 'MISS DCLOUD_ANDROID_LIBS directory does not exist.\n'
    failed=1
  fi
  if [[ -n "${DCLOUD_PROPERTIES_XML:-}" && ! -f "$DCLOUD_PROPERTIES_XML" ]]; then
    printf 'MISS DCLOUD_PROPERTIES_XML file does not exist.\n'
    failed=1
  fi
  check_config DCLOUD_APP_KEY
  signing_dir="${SNAPGET_ANDROID_SIGNING_DIR:-$project_dir/native/android/signing.local}"
  if [[ -f "$signing_dir/snapget.keystore" && -f "$signing_dir/password.txt" ]]; then
    printf 'OK   Project signing identity\n'
  else
    printf 'MISS Run pnpm android:signing create or set SNAPGET_ANDROID_SIGNING_DIR to the registered signing identity.\n'
    failed=1
  fi
  printf 'INFO Offline AppKey must match the AppID, Android package name and signing certificate SHA1.\n'
elif [[ "$mode" == android-cloud ]]; then
  printf 'INFO Cloud packaging uses HBuilderX/DCloud account, package and signing configuration; local offline SDK/AppKey are not checked.\n'
  printf 'INFO Native plugin support on this packaging route remains unverified.\n'
fi
if [[ "$mode" != ios ]]; then
  printf 'INFO Check iOS separately with pnpm run doctor ios.\n'
fi
exit "$failed"
