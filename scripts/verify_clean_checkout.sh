#!/usr/bin/env bash
# Clone the repository into a temporary directory and follow the README from scratch:
# install, test, rebuild the store offline, compare it with the committed one, and serve it.
# Usage: scripts/verify_clean_checkout.sh [git-url-or-path] [branch]
set -euo pipefail

SRC="${1:-https://github.com/chandrakantdubey/blast-radius.git}"
BRANCH="${2:-main}"
PORT="${PORT:-8799}"
WORK="$(mktemp -d)"
trap 'kill "${SERVER_PID:-0}" 2>/dev/null || true; rm -rf "$WORK"' EXIT

step() { printf '\n==> %s\n' "$*"; }

step "clone $SRC ($BRANCH) into $WORK"
git clone --quiet --branch "$BRANCH" "$SRC" "$WORK/blast-radius"
cd "$WORK/blast-radius"

step "README setup: backend and frontend"
(cd backend && uv sync --frozen)
(cd frontend && npm ci --no-audit --no-fund && npm run build)

step "backend lint and tests"
(cd backend && uv run ruff check && uv run pytest -q)

step "frontend lint and unit tests"
(cd frontend && npm run lint && npm run test -- --run)

step "reseed offline and compare with the committed store"
RESEED=(uv run python -m blast_radius reseed --store "$WORK/rebuilt.rl")
if unshare -rn true 2>/dev/null; then
  (cd backend && unshare -rn "${RESEED[@]}")
else
  echo "unshare not permitted here; reseed runs with network (it makes no network calls)"
  (cd backend && "${RESEED[@]}")
fi
(cd backend && uv run python - "$WORK/rebuilt.rl" ../data/demo.rl <<'PY'
import shutil, sys, tempfile
import relate
from blast_radius.db.dump import canonical_dump

def dump(path):
    with tempfile.TemporaryDirectory() as tmp:
        copy = f"{tmp}/c.rl"
        shutil.copyfile(path, copy)
        conn = relate.connect(copy, read_only=True)
        try:
            return canonical_dump(conn)
        finally:
            conn.close()

a, b = dump(sys.argv[1]), dump(sys.argv[2])
print("canonical dumps identical" if a == b else "DUMPS DIFFER")
sys.exit(0 if a == b else 1)
PY
)

step "serve the committed store read-only and fetch the API and UI"
(cd backend && uv run python -m blast_radius serve --store ../data/demo.rl --read-only --port "$PORT") &
SERVER_PID=$!
for _ in $(seq 1 60); do
  curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break
  sleep 1
done
curl -sf "http://127.0.0.1:$PORT/api/services" | grep -q '"name"'
curl -sf "http://127.0.0.1:$PORT/" | grep -q '<div id="root"'
git diff --quiet -- data/demo.rl
echo
echo "clean checkout verified"
