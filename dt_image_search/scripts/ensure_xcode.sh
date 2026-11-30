#!/usr/bin/env bash
# Select full Xcode for builds that compile asset catalogs, without changing xcode-select.
# Author: Codex (GPT-5)
# Created: 2026-12-01
#
# Source this script so child build processes inherit DEVELOPER_DIR.

if [[ -z "${DEVELOPER_DIR:-}" ]]; then
    xcode_developer_dir="$(xcode-select -p 2>/dev/null || true)"
    if [[ ! -x "$xcode_developer_dir/usr/bin/xcodebuild" && \
          -d "/Applications/Xcode.app/Contents/Developer" ]]; then
        xcode_developer_dir="/Applications/Xcode.app/Contents/Developer"
    fi
    export DEVELOPER_DIR="$xcode_developer_dir"
fi

if ! xcrun xcodebuild -version >/dev/null 2>&1 || \
   ! xcrun --find actool >/dev/null 2>&1; then
    echo "Error: SnapGet ShareExtension requires full Xcode, including actool." >&2
    echo "DEVELOPER_DIR=${DEVELOPER_DIR:-<unset>}" >&2
    echo "Install Xcode and complete its first-launch setup, then set:" >&2
    echo '  export DEVELOPER_DIR="/Applications/Xcode.app/Contents/Developer"' >&2
    exit 1
fi

echo "Using Xcode developer directory: $DEVELOPER_DIR"
