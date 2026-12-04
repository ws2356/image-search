#!/usr/bin/env bash
# Purpose: Report available build prerequisites and actionable native configuration gaps.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -uo pipefail
failed=0
check_command() {
  if command -v "$1" >/dev/null 2>&1; then
    printf 'OK   %s\n' "$1"
  else
    printf 'MISS %s\n' "$1"
    failed=1
  fi
}
check_command node
check_command pnpm
check_command java
check_command adb
check_command emulator
if command -v emulator >/dev/null 2>&1; then emulator -list-avds; fi
if [[ -n "${HBUILDERX_CLI:-}" && -x "$HBUILDERX_CLI" ]]; then
  printf 'OK   HBUILDERX_CLI\n'
else
  printf 'INFO Set HBUILDERX_CLI to HBuilderX executable cli for IDE device running.\n'
fi
if [[ -n "${DCLOUD_ANDROID_SDK:-}" && -d "$DCLOUD_ANDROID_SDK" ]]; then
  printf 'OK   DCLOUD_ANDROID_SDK\n'
else
  printf 'MISS Set DCLOUD_ANDROID_SDK to an extracted, matching DCloud offline SDK.\n'
  failed=1
fi
for config_name in DCLOUD_APP_ID DCLOUD_APP_KEY; do
  if [[ -n "${!config_name:-}" ]]; then
    printf 'OK   %s configured\n' "$config_name"
  else
    printf 'MISS %s required for native distribution; no value has been invented.\n' "$config_name"
    failed=1
  fi
done
if xcodebuild -version >/dev/null 2>&1; then
  printf 'OK   Xcode\n'
else
  printf 'MISS Full Xcode required for iOS builds; Command Line Tools alone are insufficient.\n'
  failed=1
fi
exit "$failed"
