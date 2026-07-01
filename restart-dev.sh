#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$ROOT/scripts/dev-down.sh"
exec "$ROOT/scripts/dev-up.sh" "$@"
