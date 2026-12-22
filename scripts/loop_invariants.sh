#!/usr/bin/env bash
# What must hold before anything is pushed (docs/build/LOOP.md §7). Runs every
# check, prints one line each and exits 1 if any failed.
#
#   scripts/loop_invariants.sh             all checks
#   scripts/loop_invariants.sh plan freeze just the named ones (for tests)
#
# Needs full history, the synced uv environment, node_modules and gitleaks
# (GITLEAKS=/path/to/gitleaks when it is not on PATH). A tool that is missing
# is a failure, never a skip.
set -uo pipefail
ROOT="${LOOP_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT" || exit 2

# Wave 0's merge on main: its frozen audits are those of tag ucglef1-v1.0.0,
# and it is an ancestor of every later branch (R5).
FREEZE_BASE="${LOOP_FREEZE_BASE:-710fb1dd4de7d3b0f71a4afb9de97db80ca4f3e4}"
FROZEN=(backend/audit/physics backend/audit/golden.lock)

unchanged_since_first_commit() { # path
  local first
  first="$(git log --diff-filter=A --format=%H -- "$1" | tail -1)"
  [ -n "$first" ] || { echo "$1 was never committed"; return 1; }
  git diff --exit-code --stat "$first" -- "$1" || { echo "$1 differs from its first commit $first"; return 1; }
}

check_plan() { # R1
  [ "$(git rev-parse --is-shallow-repository)" = false ] || { echo "needs full history"; return 1; }
  unchanged_since_first_commit docs/build/PLAN.md && unchanged_since_first_commit docs/build/LOOP.md
}

check_freeze() { # R5: changed only by P1-12 commits, and the hash reproduces
  git cat-file -e "$FREEZE_BASE^{commit}" || { echo "commit $FREEZE_BASE not found"; return 1; }
  [ -z "$(git status --porcelain -- "${FROZEN[@]}")" ] || { echo "uncommitted change to the frozen audits"; return 1; }
  if ! git diff --quiet "$FREEZE_BASE" HEAD -- "${FROZEN[@]}"; then
    local other
    other="$(git log --full-history --no-merges --format='%h %s' "$FREEZE_BASE..HEAD" -- "${FROZEN[@]}" | grep -v 'P1-12')"
    [ -z "$other" ] || { echo "frozen audits changed outside P1-12:"; echo "$other"; return 1; }
    [ -n "$(git log --full-history --no-merges --format=%h "$FREEZE_BASE..HEAD" -- "${FROZEN[@]}")" ] ||
      { echo "frozen audits changed in a merge commit"; return 1; }
  fi
}

check_physics_hash() { # R5, as ucglef1-drift-alarm.yml computes it
  local expected actual
  expected="$(awk '/^physics_dir_hash:/ {print $2}' backend/audit/golden.lock)"
  actual="$(uv run --frozen dirhash -i '*.pyc' '__pycache__' '.pytest_cache' --algorithm sha256 backend/audit/physics)" || return 1
  [ -n "$expected" ] && [ "$expected" = "$actual" ] || { echo "physics hash is $actual, golden.lock says $expected"; return 1; }
}

check_r19() { "$SCRIPTS/check_r19.sh"; }

check_secrets() { "${GITLEAKS:-gitleaks}" git . --redact --no-banner --exit-code 1; } # R9

check_licences() { # R11
  uv run --frozen python scripts/licence_gate.py python && python3 scripts/licence_gate.py npm node_modules
}

check_uv_lock() { uv lock --check; } # R17

# R17. `bun install --frozen-lockfile --dry-run` passes on a stale lockfile, so
# regenerate it in a scratch copy of the manifests and compare the bytes.
check_bun_lock() {
  local tmp manifest
  tmp="$(mktemp -d)"
  for manifest in package.json bun.lock bunfig.toml packages/ts/*/package.json apps/*/package.json; do
    [ -f "$manifest" ] && install -D "$manifest" "$tmp/$manifest"
  done
  (cd "$tmp" && bun install --lockfile-only) && cmp "$tmp/bun.lock" bun.lock
  local result=$?
  rm -rf "$tmp"
  [ "$result" = 0 ] || echo "bun.lock is stale: run bun install and commit it"
  return "$result"
}

check_ratchet() { python3 "$SCRIPTS/test_ratchet.py"; } # R4

checks=("$@")
[ "${#checks[@]}" -gt 0 ] || checks=(plan freeze physics_hash r19 secrets licences uv_lock bun_lock ratchet)
logs="$(mktemp -d)"
trap 'rm -rf "$logs"' EXIT
pids=()
for name in "${checks[@]}"; do
  "check_$name" >"$logs/$name" 2>&1 &
  pids+=("$!")
done
failed=0
for i in "${!checks[@]}"; do
  name="${checks[$i]}"
  if wait "${pids[$i]}"; then
    echo "ok    $name"
  else
    echo "FAIL  $name"
    tail -25 "$logs/$name" | sed 's/^/      /'
    failed=1
  fi
done
[ "$failed" = 0 ] && echo "loop invariants hold" || echo "loop invariants VIOLATED"
exit "$failed"
