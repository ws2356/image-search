#!/usr/bin/env bash
# Purpose: Prefer an emulator while supporting explicitly selected Android devices.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -euo pipefail
exec node "$(dirname "${BASH_SOURCE[0]}")/android.mjs" debug "$@"
