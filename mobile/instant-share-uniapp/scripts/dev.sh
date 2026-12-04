#!/usr/bin/env bash
# Purpose: Run the functional UI in a browser without pretending native features are available.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec pnpm --filter @snapget/ui dev "$@"
