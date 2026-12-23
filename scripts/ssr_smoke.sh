#!/usr/bin/env bash
# SSR smoke test for the production Cloudflare Worker build (P0-05).
# Serves dist/ with `wrangler dev` (workerd, same runtime as production) and
# asserts every listed route returns 200 and the Worker logs no errors.
#
# Usage: scripts/ssr_smoke.sh [all-domains]
#   all-domains  also check /domains/<id>/{configurator,runs,research,visualizer}
#                (build must have the VITE_QCOMPASS_* flags on).
set -euo pipefail
PORT="${SSR_SMOKE_PORT:-8790}"
# Whatever answers there now is not the build this script is about to serve.
if curl -s -o /dev/null --max-time 5 "http://127.0.0.1:$PORT/"; then
  echo "port $PORT is in use; set SSR_SMOKE_PORT to a free one" >&2
  exit 1
fi
LOG="$(mktemp)"
# A process group of its own (`set -m`): npx starts wrangler, which starts
# workerd, and a signal to npx alone reaches neither.
set -m
npx wrangler dev --config dist/server/wrangler.json --port "$PORT" --ip 127.0.0.1 >"$LOG" 2>&1 &
GROUP=$!
set +m
stop_server() {
  kill -TERM -- "-$GROUP" 2>/dev/null || true
  for _ in $(seq 50); do
    kill -0 -- "-$GROUP" 2>/dev/null || break
    sleep 0.1
  done
  kill -KILL -- "-$GROUP" 2>/dev/null || true
  rm -f "$LOG"
}
trap stop_server EXIT
for _ in $(seq 90); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" || true)
  [ "$code" != "000" ] && break
  sleep 1
done

routes=(/ /pricing /status)
if [ "${1:-}" = "all-domains" ]; then
  for d in cosmology.ucglef1 chemistry.molecular condmat.lattice amo.rydberg hep.lattice nuclear.structure gravity.syk statmech.sampling; do
    for r in configurator runs research visualizer; do routes+=("/domains/$d/$r"); done
  done
fi

fail=0
for r in "${routes[@]}"; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -L --max-redirs 3 "http://127.0.0.1:$PORT$r")
  echo "$code $r"
  [ "$code" = "200" ] || fail=1
done
# Every response the Worker renders carries the production security headers,
# a 404, a redirect and a disabled domain's page included (Gate 1 round 5,
# W0-FIX3 verifier: h3 copied them into 2xx responses only). So does what Start
# answers before any app code: 400 for a path that is not percent-encoding, 308
# for a double slash (src/server.ts).
header_routes=("/ 200" "/r5-security-headers-probe 404" "/%ff 400" "//r5-probe/ 308")
if [ "${1:-}" != "all-domains" ]; then
  # Default build: the admin page and disabled domains are not found, and an
  # unknown run id redirects to the visualizer's canonical search.
  header_routes+=("/admin/verdict 404" "/domains/chemistry.molecular/configurator 404"
    "/visualizer/r5-security-headers-probe 307")
fi
for entry in "${header_routes[@]}"; do
  r="${entry% *}"; want="${entry##* }"
  hdrs="$(curl -s -D - -o /dev/null "http://127.0.0.1:$PORT$r" | tr -d '\r')"
  # Here-strings, not `printf | grep -q`: grep leaves at the first match, printf can then
  # die of SIGPIPE, and with pipefail a header that is there counted as missing.
  code="$(head -1 <<<"$hdrs" | cut -d' ' -f2)"
  missing=()
  [ "$code" = "$want" ] || missing+=("status $code, not $want")
  grep -qi "^content-security-policy:.*frame-ancestors 'none'" <<<"$hdrs" || missing+=("CSP frame-ancestors 'none'")
  grep -qi '^x-frame-options: DENY$' <<<"$hdrs" || missing+=("X-Frame-Options DENY")
  grep -qi '^strict-transport-security: max-age=' <<<"$hdrs" || missing+=("HSTS")
  grep -qi '^x-content-type-options: nosniff$' <<<"$hdrs" || missing+=("nosniff")
  if [ "${#missing[@]}" -gt 0 ]; then
    echo "headers $r: missing $(IFS=,; echo "${missing[*]}")"
    fail=1
  else
    echo "headers $code $r"
  fi
done
if grep -q 'ERROR' "$LOG"; then
  echo "Worker logged errors:"; grep -A5 'ERROR' "$LOG" | head -40
  fail=1
fi
exit "$fail"
