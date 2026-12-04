#!/usr/bin/env bash
# Purpose: Build and embed offline UI resources before compiling the uni-app host.
# Author: GPT-6 (Codex)
# Created: 2026-12-05
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
pnpm --filter @snapget/ui build
node scripts/embed-ui.mjs
pnpm --filter @snapget/mobile build
