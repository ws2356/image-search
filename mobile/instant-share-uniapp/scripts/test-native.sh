#!/usr/bin/env bash
# Purpose: Run native security and unchanged-PC compatibility tests from the workspace.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -euo pipefail
cd "$(dirname "$0")/../native/android"
exec ./gradlew :security:test :protocol:test "$@"
