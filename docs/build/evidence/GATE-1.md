# Gate 1

> PLAN: a run survives an API restart; the workbench on a local stack reads no fixtures; A1–A9 green; contract test green; P1-01 to P1-04 tests green; drift alarm green; review and security-review subagents clean.

Head of the checks below: `48c15b0`, on 2026-12-22. After it only documents changed. Local commands ran on Python 3.12.13, the version CI and the images use.

## Gate conditions

| Condition | Command or check | Result |
|---|---|---|
| A run survives an API restart | `cd backend && uv run --frozen pytest -q tests/test_worker_queue.py -k survives_api_restart` | 1 passed, exit 0. The reloaded run is byte-identical. |
| | live browser: "killed mid-run and restarted: the page follows the run to its end" | passed in CI job 157430073082 |
| No fixture reads on a live stack | CI `playwright (live API · chromium)`, job 157430073082; each run test asserts an empty list of `/fixtures/` requests | 20 passed |
| A1–A9, contract test, queue | `uv run --frozen pytest -q tests/test_worker_queue.py tests/test_frontend_contract.py audit/agent` | 127 passed, exit 0; every one of A1 to A9 has tests in the run |
| P1-01 to P1-04 | `uv run --frozen pytest -q tests/unit/test_m1_conformal.py test_m2_trajectory.py test_couplings.py test_gb_signal.py test_natural_benchmark.py test_m4_v4_route.py test_m4_physical.py test_m4_adiabatic.py` (all in `tests/unit/`) | 89 passed, exit 0 |
| Frozen physics audits | `uv run --frozen pytest -q audit/physics` | 33 passed, exit 0 (the V2 η_B test is an expected failure outside this folder, see below) |
| Drift alarm | workflow `ucglef1-drift-alarm.yml` on `48c15b0` | success |
| Loop invariants | `scripts/loop_invariants.sh` | all 9 hold, exit 0 |

## CI on `48c15b0`: 16 of 16 green

backend 1948 passed, 3 deselected (the slow audits, 3 passed in their own job), 1 xfailed · packages 430 passed, 7 skipped · frontend 787 passed · playwright on chromium, firefox and webkit 207 passed · live API 20 passed · container smoke OK · slow audits, verify-freeze, licence gate, secrets, CodeQL (3), dependency review, SSR on workerd and lighthouse: success.

The one expected failure is the V2 η_B test. James's Decision 23 closes it in P1-08 as OPEN-WITH-GAP; nothing in the product shows a recovered value.

## Reviews

1. **R16 review and security review** of 2026-12-21, six lenses with a refuting verifier and a critic: `gate1-round2/gate1-final-review.json`. Every finding was fixed in nine lanes, each with a test that fails before; each lane had its own verifier (`gate1-round2/g1-*-verify.json`, `decision23-verify.json`, `round5-caps-*`).
2. **The verification pass** over the merged fixes (LOOP §5.3), at `a3a90ae`, two lenses: `gate1-round2/final-pass.json`.
   - Every HIGH and MEDIUM finding it checked was closed.
   - Security: no HIGH or MEDIUM; three LOW or NIT.
   - Seams: CI was red on that head in two jobs. Four MEDIUM findings: potential vectors written on Python 3.13, a watcher thread reading a dead thread's clock, sign-out that kept the session, and optional form fields without an input. Three LOW.
3. **One further round** (LOOP §5.4) fixed the four, each with a test that fails before: `W1-g1-signout.md`, LEDGER Decision-by-build 103 to 105. CI on the result is the table above. No second round was needed.

Open findings: HIGH 0, MEDIUM 0. The LOW and NIT items are in PROGRESS.md "Residuals", each with an owner in Wave 2 or 3.

## Tickets

W0 and W1 are closed: 20 of 20 DONE. P0-04 was OPEN-WITH-GAP because the frozen `test_gb_to_zero_decoupling` failed on every baseline; P1-03 fixed the cause, and it passes (`-k gb_to_zero_decoupling`: 1 passed, exit 0). The frozen folder is unchanged.

## Not shown here, because it needs James (R14)

The deployed stack: the `GCP_*`, `CLOUDFLARE_*`, `DATABASE_URL` and `SUPABASE_*` secrets, and the settings listed in PROGRESS.md. The deploy workflow was read and linted, not run. Everything above ran on a local or CI stack with its own Postgres and a mock Supabase that signs real tokens.
