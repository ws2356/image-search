#!/usr/bin/env bash
# Purpose: Provide the documented signed APK/AAB packaging entry.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -euo pipefail
exec node "$(dirname "${BASH_SOURCE[0]}")/android.mjs" package "$@"
