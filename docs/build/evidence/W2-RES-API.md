# W2-RES-API: evidence

Branch `build/w2-res-backend`, base `3accb5a`. What changed, the decisions, the
corrected tests and what other lanes need: `docs/build/lanes/W2-res-backend.md`.

**Method.** Each residual was reproduced on the base first, and has tests that
fail there for the residual's reason and pass here. The base sources are
`git archive 3accb5a`, unpacked in the scratchpad; this branch's tests ran
against them with `PYTHONPATH` on the base's `backend/src` and `packages/*/src`.
For the package tests the three new helper modules (`molecule.py`,
`quantum_path.py`, `report_seal.py`) were added to the base, where nothing calls
them, so that a test fails on behaviour and not on its import. The repository's
pytest plugin starts a throwaway PostgreSQL 16; no `DATABASE_URL` was set. No
network, no paid or credentialed call; the papers were read from arXiv by hand.

**Versions (R17).** Python 3.12.13, FastAPI 0.162.0, Starlette 1.10.0, pydantic
2.14.2, SQLAlchemy 2.1.6, psycopg 3.3.6, PyJWT 2.15.1, httpx 0.28.1, PyYAML
6.0.3, PySCF 2.14.0, NumPy 2.2.6, SciPy 1.18.1, pytest 9.2.0, PostgreSQL 16,
bun 1.4.4, uv 0.11.32.

## Done-when

The item's done-when is that every residual has a test that fails before its fix
and passes after it, and that the suites it touches pass. Command, at the
repository root:

```
(cd backend && uv run --frozen pytest -q tests/test_w2_res_api.py tests/test_citations.py \
   tests/test_verdict_api.py tests/test_g1_api_no_database.py tests/test_manifest_schemas.py \
   tests/test_request_text_is_not_code.py tests/test_worker_queue.py \
   audit/agent/test_a8_auth_tenancy.py audit/agent/test_a9_observability.py) \
&& uv run --frozen pytest -q --import-mode=importlib packages/conftest.py \
   packages/qcompass-core/tests/test_molecule.py packages/qcompass-bench/tests packages/qfull-chemistry/tests
```

Exit code 0, on `ce12928` (the wave branch merged in, and the repair below). Summary lines:

```
274 passed in 222.47s (0:03:42)
164 passed, 2 warnings in 158.74s (0:02:38)
```

Before the repair, on `f36b2b4`: 223 passed and 149 passed. The first run on `ce12928`
had one failure, at a load of 15 to 20 on four CPUs:
`test_worker_queue.py::test_fifty_concurrent_runs_complete_with_two_worker_processes`
gives 50 real runs 300 s, and they were not all done. Alone at the same load it passed
in 288 s. One run takes the same CPU time before and after the repair (0.9 s) and gives
the same energy.

## The suites it touches

| Command | Exit | Summary |
|---|---|---|
| `uv run --frozen pytest packages -q --import-mode=importlib` (CI's command) | 0 | 484 passed, 7 skipped, 2 warnings (926 s) |
| `(cd backend && uv run --frozen pytest -q -m "not slow")` (CI's command, 2,058 tests), one run | 143 | ended by a SIGTERM from outside after 1,694 tests: 1,690 passed, 1 xfailed (V2 η_B, as before), 3 failed. The two rows below close it |
| the rest: `pytest -q -m "not slow" tests/unit tests/viz audit` | 0 | 437 passed, 2 deselected (963 s) |
| the three files with a failure, corrected: `pytest -q -m "not slow" tests/test_worker_queue.py tests/test_r4_api_capacity_and_scan.py tests/test_security_gate1.py` | 0 | 86 passed (326 s) |
| `uv run --frozen ruff check packages` | 0 | All checks passed! |
| `scripts/loop_invariants.sh plan freeze physics_hash r19 secrets uv_lock` and `python3 scripts/test_ratchet.py` | 0, 0 | loop invariants hold; test ratchet OK (no marker added) |
| `bunx tsc --noEmit` | 0 | |
| `vitest run src/components/configurator` (renders the regenerated schemas) | 0 | 10 passed |
| `scripts/gen_sdk_types.sh --check` | 0 | SDK types match the API's OpenAPI document. |
| `scripts/gen_domain_results.py --check` | 0 | |

The three failures of the interrupted run:

- `test_worker_queue.py::test_heartbeat_janitor_requeue_and_dead_letter` required the job's id in the public incident, which is critic-incidents itself. Corrected (lane notes, "Corrected tests" 3).
- `test_security_gate1.py::test_sf6_backend_and_package_engines_resolve_urls_identically[sqlite:///x]`: this branch checked the URL in `database_url()`, which that test holds to a plain rewrite. The check moved to `get_engine()`; the test is unchanged.
- `test_r4_api_capacity_and_scan.py::test_r4_3_one_tenant_cannot_hold_every_slot`: two real compiles did not finish in 10 s at a load of 12 to 14 on four CPUs. The base fails the same way at that load (two of two runs); it passes in the last row.

## Before and after

| Residual | Tests | Before (`3accb5a`) | After |
|---|---|---|---|
| critic-incidents | `test_w2_res_api.py`, the four janitor tests | 4 of 4 fail: one row per job, title `Job <uuid> dead-lettered`, run id in the body, open for ever | pass |
| g1api-surrogate | same file, `test_half_a_surrogate_pair_*` | 3 of 4 fail with 500 | pass |
| g1api-verdict-502 | `test_verdict_api.py` | 8 fail: criteria that are text, lists or null are 500; `DELIVERED` with no criterion met is 200; a hand-written file and an edited report are served as the latest | pass |
| g1api-bad-database-url | `test_g1_api_no_database.py` | 11 fail: the lifespan raises `ValueError`, `ArgumentError`, `ModuleNotFoundError` or `TypeError`; `sqlite:///…` starts | pass |
| ops1-foreign-driver | `test_cli_without_database.py` | 5 of 5 new URLs fail | pass |
| g1api-run-404-code | `test_a_run_s_routes_agree_on_status_and_code` | 404 with `INVALID_INPUT` | 422 |
| g1res-scan-list-row | the two scan tests | 2 of 2 fail: 500 for the list; 255 levels are stored, answered with 500, and break the list | pass |
| g1res-model-limits | `test_a_problem_its_kernel_cannot_take_…` (21 cases), `test_parameters_too_large_…` | 22 of 22 fail: 202, then "internal error" or a number | pass |
| g1-geometry-eval (found here, HIGH) | `test_molecule.py`, `test_geometry_text.py`, `test_request_text_is_not_code.py`, `test_an_expression_in_a_geometry_…` | the expression ran in all five geometry forms and both basis-data forms; a geometry that named an `.xyz` file was read and computed (−1.11676 Ha) | refused, nothing ran, nothing opened |
| g1res-bench-quantum | `test_quantum_results.py` | 6 of 7 fail (the seventh tests the helper alone): the placeholder's number is stored and printed | pass |
| sec-api-1, sec-api-2 | `test_the_literature_routes_…`, `test_metrics_need_…`, `test_only_these_routes_answer_without_a_credential`, A8 | 4 of 4 fail: 200 without a credential | pass |
| sec-api-5 | `test_a_model_id_is_never_a_path`, `test_the_model_routes_answer_4xx_…` | 6 of 6 fail. Run by hand on the base: `install_model("../../escaped")` writes `~/escaped.gguf` and `~/escaped.manifest.json` | pass |
| g1pass-verdict-cosmology | `test_phase3_verdict.py` | cosmology cannot be delivered; a comment or a note counted as a citation | pass |
| g1pass-explain-audit | `test_explain_audit_gives_the_reason_…` | "FAIL with value=0.2 against tolerance=1000000.0", no reason | pass |
| cite-guard-audit | `test_citations.py` | with the new records on the base, `test_every_citation_on_a_run_s_audit_is_verified` fails: its S15 block says nothing | pass |
| ops5-redaction | the redaction tests | 35 of 36 fail (the other checks that plain text stays as it was); 128 kB of `-eyJaaaa` takes 3.7 s, and four times as long for each doubling | pass; 1 MB takes about a second or less for every pattern tried |
| phys5-budget | `test_the_uncertainty_budget_is_called_nominal_…` | S9 and S5 give the number without a word about it | pass |

Totals on the base: `test_w2_res_api.py` 78 failed, 4 passed (without the
linear-time test, which would take minutes there); `test_citations.py`,
`test_verdict_api.py`, `test_g1_api_no_database.py` and A8 together 21 failed,
99 passed; the four package files 26 failed, 44 passed.

## The repair

After the verification of `2430eb3` (lane notes, "The repair after the
verification"). "Before" is this branch's tests, or the same script, on the sources
of `2430eb3` with `PYTHONPATH`.

| Finding | Before (`2430eb3`) | After |
|---|---|---|
| Several secrets in one text: `test_every_one_of_several_jwts_is_redacted` (2 and 3 JWTs, 21 separators), `test_no_run_of_secrets_leaves_a_piece_of_one` (3,000 seeded texts, every kind, whole and wrapped) | 25 of 43 fail | pass |
| The same generator outside the suite, 60,000 texts, three seeds | in 5,000 texts, 5,435 pieces of a secret were left | none left; none that `3accb5a` took out is left |
| Cost of the check: `test_the_most_expensive_molecule_is_cheap_to_build` | 4 of 4 fail: 3 to 5 s of CPU | pass: 0.03 to 0.1 s |
| The same through the API: `test_no_problem_is_expensive_to_check` | 4 of 5 fail: 5.8 s and 6.6 s for the two geometries; for the other two, no limit on what is named | pass: 0.4 s and 0.04 s |
| Two atoms 1e-6 Å apart; eleven elements (`IMPOSSIBLE`) | 2 of 2 fail: 202 | 422 |
| Number of problems named: `test_an_answer_names_a_hundred_problems_and_counts_the_rest` | fails | passes |
| A basis name that is a file's name: `test_a_basis_that_is_a_file_s_name_is_not_read` | 4 of 4 fail; run by hand, the expression in the file ran | pass |

**The load test**, against a real `uvicorn` with one key, 7.5 kB of labelled atoms
and an impossible charge (CPUs shared with other lanes, load 12 to 20):

| | Before | After |
|---|---|---|
| one submit | 422 after 9.8 s | 422 after 0.24 s |
| 12 in flight, all answered after | 135 s | 0.76 s |
| `GET /api/qcompass/scans` meanwhile | 5.7 s | 0.7 s |

**The bound on the check.** For each of the 390 basis sets PySCF 2.14.0 has, plain
and uncontracted, 500 labelled atoms of the ten elements that take longest to read:
0.14 s of CPU for the worst. With twenty elements it would be 0.32 s. Z-matrix text
of 500 atoms takes 0.08 s, 1 MB of separators, comments or digits 0.12 s at most.

**What dropping the labels changes.** 2,500 random geometries (labels, ghosts,
nuclear charges, mixed case, eleven basis sets) against `2430eb3`: 1,497 have the
same electrons, charges, coordinates, overlap and kinetic integrals and nuclear
repulsion, bit for bit; 1,003 are refused with the same words; none differs. A first
run found one difference, `X.e`, which PySCF reads as xenon's basis set without its
charge; that symbol is refused now.

**Atoms that are close but accepted.** H, He, Li and O pairs from 1.0e-5 to 0.1 Å,
three basis sets, FCI and CCSD(T): 83 give an energy and 12 end as
`COMPUTATION_FAILED`; none ends in an internal error.

**The suites on `ce12928`:**

| Command | Exit | Summary |
|---|---|---|
| `(cd backend && uv run --frozen pytest -q -m "not slow")`, one run at a load of 6 to 15 | 1 | 2184 passed, 3 deselected, 1 xfailed (V2 η_B, as before), 1 failed: `test_r4_3_one_tenant_cannot_hold_every_slot`, where a real compile did not finish in 10 s (see "The three failures" above) |
| the file with that test, alone at a load of 6 | 0 | 31 passed |
| `uv run --frozen pytest packages -q --import-mode=importlib` | 0 | 506 passed, 7 skipped, 2 warnings |
| `bunx vitest run` | 0 | 50 files, 836 tests passed. An earlier run at a load of 13 failed `apiOutage.test.tsx`, "the same for 'a signed-in user'", which came with the wave branch; alone it passes |
| `uv run --frozen ruff check packages`; `scripts/gen_sdk_types.sh --check`; `scripts/gen_domain_results.py --check`; `scripts/gen_potential_vectors.py --check` | 0 | |
| `scripts/loop_invariants.sh plan freeze physics_hash r19 uv_lock`; `python3 scripts/test_ratchet.py` | 0 | loop invariants hold; test ratchet OK, no marker added |
| `gitleaks git . --log-opts=HEAD` (this branch's history) | 0 | no leaks found. Without `--log-opts` it also reads the other lanes' branches and reports two lines of `697ae2c` on `build/w2-router`: the `clientToken` of a recorded request |

They contain every test of W2-RES-SCIENCE's done-when command.

**What the redaction does not find:** a key joined to another by `-` or `_` whose own
text is wrapped over lines keeps its later lines, as on `3accb5a`.

## No physics result changed

- 154 problems, edge values included, over the seven domains, before and after:
  the 55 that run on both sides give the same number. The one difference, in the
  last digit (O atom, CCSD(T)), also appears between two runs of the base.
- `scripts/gen_domain_results.py --check`: exit 0. The seven domains' real runs
  are the committed ones.
- `test_the_atoms_are_the_ones_pyscf_reads` compares the parsed atoms with
  PySCF's own for Cartesian and Z-matrix text, bit for bit.
- `backend/audit/physics/**` and `golden.lock` are untouched. The only change in
  `m7_infer` is the text of two notes.

## The audit's citations

`citations.json` has 17 new records, for what each check cites. The papers were
read for this (`pdftotext` of the arXiv PDFs). Where a paper does not state the
check itself, the record says so: 1702.07689 and 2007.08029 print no Bogoliubov
coefficients (S1), 2007.08029 says nothing about H falling (S4), and we found no
ghost bound in 2403.09373 (S10, which P1-08 settles).
