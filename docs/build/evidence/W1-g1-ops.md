# Evidence: W1 Gate 1 lane G1-OPS (`build/w1-g1-ops`)

Base `e050a34`, 2026-12-22. Lane notes: `docs/build/lanes/W1-g1-ops.md`.

Versions: Python 3.13.18 (CI uses 3.12), uv 0.11.32, bun 1.4.4, PostgreSQL
16.15, pytest 9.2.0, SQLAlchemy 2.1.6, psycopg 3.3.6, typer 0.27.3, PySCF
2.14.0, PyYAML 6.0.3, ruff 0.17.3, mkdocs 1.6.1, jq 1.7, git 2.43.0,
actionlint 1.7.7.

**Before** is `git archive e050a34` in its own directory with this branch's
test files copied in and `PYTHONPATH` on its own sources; **after** is this
branch. `packages/` tests run as
`pytest -c pyproject.toml --rootdir . -q <file>` from the root, backend tests
as `pytest -q <file>` in `backend/`.

| Finding | Test file | Before | After |
|---|---|---|---|
| r2-capabilities-9 | `packages/qcompass-bench/tests/test_cli_without_database.py` | exit 1: 6 failed, 1 passed | exit 0: 7 passed |
| critic-verdict-workflow | `packages/qcompass-bench/tests/test_verdict_workflow.py` | exit 1: 4 failed | exit 0: 4 passed |
| critic-cuda-build | `backend/tests/test_deploy_gpu_worker.py` | exit 1: 12 failed | exit 0: 12 passed |
| sec-api-3 | `backend/tests/test_physics_label_gate.py` | exit 1: 11 failed | exit 0: 11 passed |
| sec-api-4 | `backend/tests/test_ci_actions_pinned.py` | exit 1: 3 failed, 9 passed | exit 0: 12 passed |
| r2-capabilities-17 | `packages/qcompass/tests/test_readme_claims.py` | exit 1: 2 failed | exit 0: 2 passed |
| r2-capabilities-15 | `backend/tests/test_agent_demo_notebook.py` | exit 1: 1 failed | exit 0: 1 passed |
| r16-claims-4 (e) | `backend/tests/test_security_gate1_release_r3b.py` | exit 1: 1 failed, 5 passed | exit 0: 6 passed |
| critic-worker-memory (manifests) | `backend/tests/test_deploy_config.py` | exit 1: 1 failed, 16 passed | exit 0: 17 passed |
| d23-preprint-release | `backend/tests/test_docs_site_scripts.py` | see below | exit 0: 5 passed |

The passing test of r2-capabilities-9 on the base is its control: with a
database, `run` recorded and `leaderboard` read it back.

## r2-capabilities-9

`env -u DATABASE_URL python -m qcompass_bench.cli <command>`:

| Command | Before | After |
|---|---|---|
| `run --domain chemistry --instance h2` | exit 1, `DatabaseNotConfigured` traceback, no row | exit 0, the row below, then `BLOCKED-ON-JAMES:DATABASE_URL: 1 of 1 results not recorded` |
| `report` | exit 1, traceback | exit 0, `BLOCKED-ON-JAMES:DATABASE_URL: there is no leaderboard to read without it` |
| `leaderboard` | exit 1, traceback | exit 0, the same line |

```
| chemistry | h2 | 0.1.0 | 4.181 | -1.13728 | — | ✓ | 4f053f06ad44813… |  |
```

## critic-verdict-workflow

- On GitHub: run 46784948601 (2026-12-02, `main`). Every step passed up to "Open / update FAILED-domain issues", which ended with exit code 1 and no message.
- `uv sync --package qcompass_bench --dry-run` would install 49 packages, of them `qcompass-bench` and `qcompass-core` from the workspace. The new command installs 97, with all seven `qfull-*` and `ucgle-f1`.
- `gh api repos/jamesrhule/cosmic-forge/labels` lists none of `phase-3`, `verdict`, `descope-candidate`.
- The new workflow's own steps, run here in order in a fresh Python 3.12 environment:

```
[Sync workspace] exit 0                          Installed 97 packages
[Run verdict pipeline] exit 0                    summary: {'DELIVERED': 0, 'PENDING': 8, 'FAILED': 0}
[every domain is reported] exit 0                8 domains reported
[Open / update FAILED-domain issues] exit 0      no FAILED domain
```

The tests also give the count step a report with seven domains, with none (the
report of 2 December) and no report at all: it fails each time.

## critic-cuda-build

The tests run each job's own scripts in order with a fake `docker` and
`gcloud`. Before, with a CUDA build that fails: `the API deploy stopped at:
docker build -f docker/Dockerfile.cuda12`, and no `services replace` call.
After: `qcompass-api` and `qcompass-worker-cpu` are deployed and `gcp-gpu`
fails alone. The image itself has not been built (CI-PENDING, `P3-07.md`).

## sec-api-3

`gh api .../pulls/5` returns `changed_files` as a number, so
`contains(changed_files, 'backend/audit/golden.lock')` is false for every PR.
Before, no step of `ci.yml` read the label. The tests run the new step on real
merge commits: golden.lock changed or deleted without the label, with
`physics-reviewed-later`, or with unreadable labels fails; with the label, or
with golden.lock unchanged by this PR, passes.

## sec-api-4

`git ls-remote --tags` on 2026-12-22: `actions/checkout` v4 = `11d5960a` (v4.4.0),
`actions/upload-artifact` v4 = `ea165f8d` (v4.6.2), `oven-sh/setup-bun` v2 =
`0c5077e5` (v2.2.0), `github/codeql-action` v3 = `107d1bed` (v3.39.7, peeled).
`phase3-verdict.yml` moves from setup-uv v3 to the v6.8.0 commit `ci.yml` uses.
`actionlint .github/workflows/*.yml` reports no error in any workflow; its
shellcheck notes (info) are on quoting in lines this lane did not write, and on
the `envsubst` argument, which is meant to stay literal.

## r2-capabilities-17 and r2-capabilities-15

- `qcompass-bench verdict run` on this branch: `{'DELIVERED': 0, 'PENDING': 8, 'FAILED': 0}`. Before: `assert 'DELIVERED' not in 'QCompass me...l-* plugins.'`.
- `uv sync --frozen --package qcompass --dry-run` installs the seven `qfull-*` and not `ucgle-f1`.
- The notebook's first code cell in a clean environment: `TypeError: string indices must be integers, not 'str'`, because `/mcp/tools` answers 401.

## r16-claims-4

| Statement | Checked with | Result |
|---|---|---|
| (a) `planErrors.test.ts` 14 passed | `bunx vitest run src/lib/__tests__/planErrors.test.ts` | exit 0, `Tests 12 passed (12)`; the file has one commit |
| (b) 14 annotations | `grep -rn @endpoint src/services` | 24; 14 at `4fd1356`, when P4-01.md was written |
| (c) `<run>/provenance.json` | `worker.py:728`, `test_worker_queue.py:328` | `provenance-<job>-<attempt>.json` |
| (d) `P1-04.md` first Status line | its 2026-11-30 section, PROGRESS | DONE |
| (e) cuda12 "until James decides" | LEDGER Decision-by-build 5 | never published |

## d23-preprint-release

Fixed by `9a7a645`, before this lane. Checked on this branch:

- `mkdocs build` with `docs/requirements.txt` installed by hash: exit 0. The site has five pages and a search index; `grep -rliE 'preprint|references\.bib|1702\.07689|Kawai'` finds nothing in it.
- `test_docs_site_scripts.py` with `mkdocs.yml` as it was before `9a7a645`: exit 1, `test_the_preprint_and_its_bibliography_stay_out_of_the_site` fails.
- With a reference-style link to `paper/preprint.md` added to `index.md`: exit 1 with this branch's test. The earlier test passed it.

## Further round 1: the verifier's three LOWs and one NIT

**Before** is `62380e4` with the new tests; **after** is `fbc158c`.

| Item | Test | Before | After |
|---|---|---|---|
| `DATABASE_URL` that is not a URL | `test_cli_without_database.py` | exit 1: 1 failed, 7 passed | exit 0: 8 passed |
| `run.services.list`, `maxScale` | `test_deploy_gpu_worker.py` | exit 1: 2 failed, 12 passed | exit 0: 14 passed |
| the sync test, in a copy uv never built | `test_verdict_workflow.py` | exit 1: 1 failed, 3 passed | exit 0: 4 passed |

- By hand, with the verifier's URL (`postgresql://postgres:<a>@<b>:<c>@db.example.invalid:5432/postgres`). Before: exit 1 for all three commands, a traceback that ends in `ValueError: invalid literal for int()` and quotes `<c>`, no row. After: `run` prints the h2 row (-1.13728) and `1 of 1 results not recorded: ArgumentError (is DATABASE_URL a database URL, its password percent-encoded?)`; `report` and `leaderboard` print `leaderboard not read:` and the same; exit 1, no part of the password.
- The two checks still fail on a broken input: with the old `uv sync --package qcompass_bench` the sync test is red; with a manifest whose `maxScale` cannot be read, the deploy is refused before the build.
- Not checked against Google's documentation (`docs.cloud.google.com` is not reachable from here): the IAM roles, and what Cloud Run does with a minimum above the maximum. gcloud 570.0.0's client has `services.list` as `v1/projects/*/locations/*/services`, a call on the project and region.

## Suites

First pass, on `0fab716`, which contains `build/w1-foundations` at `a058446`
(G1-API and Decision 23 merged).

| Command | Result |
|---|---|
| `uv run --frozen --no-sync pytest packages -q --import-mode=importlib` | exit 0: 417 passed, 7 skipped |
| `cd backend && uv run --frozen --no-sync pytest -q -m "not slow"` | exit 1: 1 failed, 1490 passed, 3 deselected, 1 xfailed |
| that one failure alone, three times | exit 0 each time: 1 passed, 43 deselected |
| `scripts/loop_invariants.sh` | exit 0: all nine checks |
| `uv run --frozen ruff check packages` | exit 0 |
| `bunx prettier --check docs/qcompass/deployment.md deploy .github/workflows` | exit 0 |

The one failure is
`test_security_gate1.py::test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout`,
recorded in PROGRESS as `g1api-worker-test-timing`. Its job limit is 0.5 s and
covers the start of the handler's process, so on a busy machine (load 15 to 18
here) the job is stopped before the handler begins and the test's `started`
file is missing. The job itself ends as it should, with `JOB_TIMEOUT`.
`build/w1-g1-results` has the fix (`8af5ef4`). This lane changes no backend
source, only tests, `README.md` and the notebook's first cell.

Further round 1, on `fbc158c`, which contains `build/w1-foundations` at
`d125ed4` (G1-PHYS merged). The commits after it change only this file and the
lane notes.

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest packages -q --import-mode=importlib` | exit 0: 418 passed, 7 skipped |
| `cd backend && ../.venv/bin/python -m pytest -q -m "not slow"` | exit 1: 1 failed, 1561 passed, 3 deselected, 1 xfailed |
| that one failure alone, three times | exit 0 each time: 1 passed, 43 deselected |
| `scripts/loop_invariants.sh` | exit 1: eight checks pass, `secrets` fails on another branch's commit, see below |
| `gitleaks git . --redact --no-banner --exit-code 1 --log-opts=HEAD` | exit 0: 638 commits, no leaks |
| `.venv/bin/ruff check packages` | exit 0 |
| `actionlint -shellcheck= .github/workflows/*.yml` | exit 0 |
| `bunx prettier --check docs/qcompass/deployment.md deploy .github/workflows` | exit 0 |

The one failure is again `g1api-worker-test-timing`, and `8af5ef4` is on
`build/w1-g1-results` only.

`secrets` scans every fetched branch. Its one finding is `generic-api-key` at
`backend/tests/test_domain_results.py:311` in `3113e66`, a commit of
`build/w1-g1-results`. The line is a comment that lists finding ids, not a
secret, and no commit of this branch has it. `376ed57` on that branch lists it
in `.gitleaksignore`.

The "before" figures in the first table were run a second time, on a fresh
copy of `e050a34`, for the nine test files that have one: the same counts.
