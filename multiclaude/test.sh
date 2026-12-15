#!/usr/bin/env bash
# Runs the add-in's seam tests in a real multiclaude core: a throwaway clone of a multiclaude checkout
# with the add-in installed by install.sh, as on the server.
#   multiclaude/test.sh [MULTICLAUDE_CHECKOUT_OR_URL] [--branch NAME] [pytest args...]
# Default checkout: $ASSISTANT_ROOT or ~/assistant. Needs git, jq and uv (or pytest). Linux only:
# multiclaude's test fixtures are. The same shape as the other add-ins' test.sh, so the pre-deploy
# check of a new multiclaude `live` runs them all alike.
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SOURCE="${ASSISTANT_ROOT:-$HOME/assistant}"
if [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; then SOURCE="$1"; shift; fi
BRANCH=()
if [ "${1:-}" = "--branch" ]; then BRANCH=(-b "${2:?--branch needs a name}"); shift 2; fi
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

git clone -q "${BRANCH[@]}" "$SOURCE" "$WORK/multiclaude"
cd "$WORK/multiclaude"
echo "multiclaude $(git rev-parse --short HEAD)"
# install.sh needs an owner in users.json; a clone has none (the tests write their own).
[ -f users.json ] || printf '{"alice": {"role": "owner", "display": "Alice"}}\n' > users.json
"$HERE/install.sh" --root "$WORK/multiclaude" --user alice >/dev/null
install -m 644 "$HERE"/tests/test_*.py tests/addons/
[ $# -gt 0 ] || set -- tests/addons/test_bambu_in_core.py
if command -v uvx >/dev/null; then
  uvx -q --with pytest pytest -q -p no:cacheprovider "$@"
else
  python3 -m pytest -q -p no:cacheprovider "$@"
fi
