#!/usr/bin/env bash
# Keep SnapGet screen contracts in the shared WebUI test runner.
# Author: Codex (GPT-5); Updated: 2026-11-30
set -euo pipefail

this_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
args=(exec vitest run tests/snapget.snapshots.spec.ts)
while [ "$#" -gt 0 ]; do
    case "$1" in
        -r|--record) args+=(--update); shift ;;
        -t|--test-id) args+=(-t "$2"); shift 2 ;;
        -h|--help) echo "Usage: $0 [-r|--record] [-t|--test-id <filter>]"; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
done
cd "$this_dir/../../webui"
package_manager="$(node -p "require('./package.json').packageManager")"
npm exec --yes "--package=$package_manager" -- pnpm "${args[@]}"
