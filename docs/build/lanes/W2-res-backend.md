# W2, lane res-backend (`build/w2-res-backend`)

Base `3accb5a` (`build/w2-integration`). The wave branch is merged in as far as
`26c41e7`; the two conflicts (`classical.py`, `citations.json`) are resolved here.

## W2-RES-API: the API and service residuals

Evidence: `docs/build/evidence/W2-RES-API.md`. Each residual was reproduced on
the base first.

### Found while doing it: HIGH, fixed here

**g1-geometry-eval** (the coordinator's name for it). A chemistry run's `geometry` and `basis` are a
tenant's text, and they went to PySCF as they were. PySCF passes a coordinate it
cannot read as a number to Python's `eval`, does the same for numbers in basis
data, and opens a string that names a file. So a member with the `run` scope
could have had the worker evaluate an expression, with the worker's
environment, or open a file. Present on `main` since the chemistry plugin.
`qcompass_core.m13_classical_reference.molecule` now reads the text and gives
PySCF symbols, numbers and a basis set's name only. The coordinator took the fix
to `main` on a branch of its own (`build/w1-geometry-eval`) and had it reviewed;
`molecule.py`, `test_molecule.py`, `test_geometry_text.py` and
`test_request_text_is_not_code.py` were taken from that branch (`7d8931c`), with
the review's two changes: a number pattern without quadratic time, and comments
after an atom. This branch adds the check at submit (`check_molecule`), the other
models' limits and, after its own verification, what "The repair" below lists;
its `molecule.py` and `test_molecule.py` are the newer ones.

### State of each residual

| ID | State | What changed |
|---|---|---|
| critic-incidents | FIXED | Migration `20261222150000`. One open incident for the queue, no ids in it, resolved by the janitor once no job has been dead-lettered for 15 minutes. Rows the old janitor wrote lose their ids and are resolved. |
| g1api-surrogate | FIXED | One check (`api_errors.unusable_json`) before anything uses the body: `validate_config` answers with a diagnostic, the other tools, `POST /api/runs` and the domain submit route with 422. |
| g1api-verdict-502 | FIXED, both halves | The report is read with strict models, so any other shape is 502 naming the file. The pipeline ends its YAML with a seal (SHA-256 of the text above); a file in its shape without the seal is synthetic, one changed after sealing is 502. |
| g1api-bad-database-url | FIXED | Where the engine is made, a value that is not a `postgresql://` URL psycopg can use is `DatabaseUrlInvalid`, a `DatabaseNotConfigured`: the API starts, `/readyz` and the routes are 503 with the marker and the reason, never the value. A SQLite URL, which was accepted, is refused too. |
| ops1-foreign-driver | FIXED | The same check in `qcompass_core.db`, as one `ArgumentError` with a fixed text; the CLI already prints that as one line and exits 1. |
| g1api-run-404-code | FIXED | The error's code sets the status: 422 `INVALID_INPUT` for an id the database refuses, as on `/audit`; 404 `NOT_FOUND` for a run that is not there. |
| g1res-scan-list-row | FIXED | Rows are decoded one at a time. The list returns the readable ones and the ids of the others in `unreadable`; `GET` of such a scan is 502, `DELETE` works. A scan the list could not return is 422 when it is saved. The recorded number was one too low for objects: 254 levels are stored and listed, 255 were stored, answered with 500 and broke the list. |
| g1res-model-limits | FIXED | See the list below. |
| g1res-bench-quantum | FIXED | The API's rule for a quantum result moved to `qcompass_core.quantum_path` and `qcompass-bench` uses it. The note names the kernel, or says the path is a placeholder. A stored row without a kernel's name shows no quantum energy. |
| sec-api-1 | FIXED | Both literature routes need `read`. |
| sec-api-2 | FIXED | `GET /metrics` needs an API key with the new scope `metrics`. |
| sec-api-5 | FIXED | `models.base.model_file`. The recorded text was too narrow: `POST /v1/chat` with `provider: "llamacpp"` built a path from the model id too, for any member. Such an id is 422 there and 400 on the model routes. |
| g1pass-verdict-cosmology | FIXED | Evidence is looked up under the short domain name; the report keeps the plugin's name. The bibliography match is now an entry's key, not the text anywhere in the file. |
| g1pass-explain-audit | FIXED | The check's notes end the text. |
| cite-guard-audit | FIXED | `test_citations.py` covers the ids `audit.py` attaches (17 new records), requires the bibliography's audit block to say the same, and fails on a literature file it does not know. |
| ops5-redaction | FIXED | Upper case, percent-encoding (any number of characters, up to three times), line breaks and what `json.dumps(default=str)` writes, for every token in a text (the first version stopped after the first of several JWTs; see "The repair"). Also linear: 128 kB of `-eyJaaaa` took 3.7 s. |
| phys5-budget | labelled (P1-07 closes it) | S9's value, S5's tolerance and `eta_B.budget` in the API say that the number is nominal. A fourth place does not yet: the sentence in `eta_B.refusal` ("uncertainty budget 0.00559 exceeds 0.005", `pipeline.py`). `UncertaintyBar` would show it, but no page uses that component. |

**g1res-model-limits, what is refused at submit now** (each used a run and
ended in "internal error", or gave a number for a problem that does not exist):
an OTOC site off the chain; a Hubbard lattice with a side below 1; an electron
number beyond 2 per site; a MIS edge to a node that does not exist; an odd
Majorana count; a negative seed where NumPy draws with it; NaN or infinity in any
number; a basis PySCF does not have, or has not for an element; an atom that is
no element; two atoms in one place, or closer than PySCF accepts (1e-5 bohr);
more than ten different elements; a charge or spin the electrons cannot have;
an active space that cannot hold its electrons. A finite number too large for its
kernel is `COMPUTATION_FAILED`, not an internal error.

### Decisions by build

1. **A dead-lettered job is a public incident for as long as jobs keep being dead-lettered, and names nobody.**
   - Why: PLAN P3-02 asks for the `system_incidents` row and P3-09 for "incidents feed /status", so the row stays. A dead letter means that a worker died on a job as often as the job may be tried, which is a fault of the service. Fifteen minutes without another one closes it. An admin who changes its status takes it over.
   - Cost: `/api/public/status` is still 503 while it is open.
   - Pinned by: `backend/tests/test_w2_res_api.py::test_the_incident_closes_itself_once_no_job_is_interrupted`, `::test_an_incident_an_admin_took_over_or_wrote_is_left_alone`.
2. **`/metrics` takes an API key with the scope `metrics`; no new secret name.**
   - Why: R9 allows only the secret names of PLAN Part 6, and R20 one auth system. The counters are the whole deployment's, so no tenant role has the scope, `admin` included; only an operator issues keys, and this one opens nothing else.
   - Cost: a scrape needs the database, so without it the answer is 503. P3-09's collector needs a key.
   - Pinned by: `::test_metrics_need_a_key_only_an_operator_can_issue`; A9 is unchanged.
3. **The verdict's seal is a checksum, not a signature.**
   - Why: it shows that nobody typed or edited the file. Whoever can write to that directory can run the pipeline there, so a key would add a secret and prove no more. Extends Decision-by-build 69; reports written before it have no seal and none has been published.
   - Pinned by: `backend/tests/test_verdict_api.py::test_a_hand_written_report_in_the_pipeline_s_shape_is_synthetic_and_never_the_latest`, `::test_a_report_edited_after_the_pipeline_wrote_it_is_refused`.
4. **An unreadable scan is reported by its id, not dropped and not shown as empty.**
   - Why: an empty payload would be a changed result, and a silent gap hides data. With the id the tenant can delete it.
   - Pinned by: `::test_one_unreadable_scan_does_not_hide_the_others`.
5. **Coordinates are plain numbers.** PySCF also took expressions (`1.4*0.529`) and a file's name; both are refused. Nothing in the repository used either.
   - Pinned by: `packages/qcompass-core/tests/test_molecule.py`, which also shows that Cartesian and Z-matrix text gives bit for bit the atoms PySCF reads.

### Corrected tests

1. `backend/audit/agent/test_a8_auth_tenancy.py`, `_TENANT_FREE`
   - Old: `/metrics` and both literature routes listed as answering without a tenant.
   - New: the three lines are gone, so `test_every_other_route_still_requires_a_tenant` requires a tenant for them.
   - Proof: tightened. With the new list the test fails on the base.
2. `backend/tests/domain_result_handlers.py::_engine_value_error` (a helper of `test_a_failed_run_returns_its_reason_and_never_internals`)
   - Old: `compute_reference(GravityProblem.model_validate({..., "syk_dense": {"N": 5}}))`.
   - New: `qfull_grav.classical._majoranas(5)`.
   - Proof: the model refuses N = 5 now, before the kernel. The case is for a `ValueError` the kernel raises; it raises the same one, and the test's assertion is unchanged.
3. `backend/tests/test_worker_queue.py::test_heartbeat_janitor_requeue_and_dead_letter`
   - Old: an incident whose title holds the job's id: `… where title like %s", (f"%{job.id}%",)`, `assert error.startswith("dead-letter")`, `assert len(incidents) == 1 and "max_attempts=2" in incidents[0][1]`.
   - New: `assert error == "dead-letter: lease expired after 2 attempt(s)"`, one incident in the whole table, with a body, holding neither the job's id nor the run's.
   - Proof: the old assertion is critic-incidents itself, since anyone can read that table. The attempts are still asserted, on the job, where the tenant and the operator read them. The new assertion fails on the base.
4. `packages/qcompass-bench/tests/test_cli_without_database.py`: five URLs added to an existing parametrization; nothing changed.
5. `backend/tests/test_verdict_api.py::test_a_broken_report_says_so_and_is_never_skipped`: nine contents added; nothing changed.

### Removals with replacement

- `domain_results._quantum_path`'s rule and `_PLACEHOLDER_KERNEL` → `qcompass_core.quantum_path`.
- `LeaderboardStore`'s own `ValueError` handling → `qcompass_core.db._is_readable`.
- `gto.Mole()` in `pyscf_adapter.py`, `qfull_chem/classical.py` (twice) and `quantum_sqd.py` → `build_molecule`.
- `models.registry._MODELS_DIR` → `models.base._MODELS_DIR`.
- `contract_routes._criterion` → `_PipelineCriterion` and `_from_pipeline`.

### Shared files touched (for the wave's owner)

- `supabase/migrations/20261222150000_qcompass_dead_letter_incident.sql` and its down file. It replaces `reap_expired_jobs()` as `20261221100000` left it. Nothing in `test_db_privileges.py` changes: no new object, and `create or replace` keeps the grants.
- `packages/ts/qcompass-frontend-sdk/openapi.json` and `src/generated/openapi.ts`: `scripts/gen_sdk_types.sh`.
- `src/components/configurator/__tests__/fixtures/manifest-schemas.json` (res-frontend's folder): four `"minimum": 0` for seeds, written by `backend/tests/test_manifest_schemas.py` and prettier.

At the merge, run both generators again.

### What others need

- **P3-09** (W3): the scraper's key: `AuthStore().issue("ops", ["metrics"], ttl_seconds=None)`, sent as the bearer token.
- **P6-03** (W4): `phase3_verdict` counts FeMoco's `"unavailable"` classical hash as one of the three reproducible results. Not changed here.
- **res-frontend**: `GET /api/qcompass/scans` has a new field `unreadable`; no page has to show it.

### Remaining

None of the sixteen. The first submit of a chemistry problem imports PySCF in the API process (about a second, in a thread) where it is installed; where it is not, the worker makes the same check. After that the most expensive geometry found takes 0.14 s of CPU to check.

## W2-RES-SCIENCE: the physics-text, constant and custom-potential residuals

Evidence: `docs/build/evidence/W2-RES-SCIENCE.md`. Each residual was reproduced on
`3accb5a` first. No physics result changed: trajectories are bit for bit the
same, and 196 honest custom potentials keep their symbolic form and values.

### State of each residual

| ID | State | What changed |
|---|---|---|
| cite-comments | FIXED | 1/4 - ln 2 is -0.4431, cited to cond-mat/9809163 Eq. 13 with three records in `citations.json`; the open chain of ten sites has -0.4258. The CCCBDB and Reiher credits are gone: the bond lengths are the package's choice. S-chem-3 compared N2 with a band of 2 Ha credited to CCCBDB; it now compares with the energy PySCF 2.14.0 gave here, and says that this shows it has not moved, not that it is right. |
| d23-h2-constant | FIXED | The constant was PySCF's energy at R = 0.741 Å; the tests use 0.74 Å. `test_h2_reference.py` computes the full-CI energy from the STO-3G functions without PySCF: -1.137283834 Ha. The three tests hold that and compare to 1e-8 Ha instead of 1e-3. A fourth place, `test_domain_result_labels.py`, had -1.1373 credited to Szabo and Ostlund. |
| phys5-docstrings | FIXED | See "Recorded text that was wrong" for one of the statements. `test_m4_v4_route.py` now checks every number the docstrings quote. |
| phys5-budget | labelled in W2-RES-API; closed by P1-07 | S9's value, S5's tolerance and `eta_B.budget` in the API say "nominal"; the sentence in `eta_B.refusal` does not yet (see "The repair", "Not fixed"). `UncertaintyBar` would show it, but no page uses that component, and η_B's own ± is not published while η_B is refused. Not touched here. |
| caps-random-verdict | FIXED | While a custom potential is built or compiled, sympy's assumption queries have a fixed order. A run's own compile has five times the CPU time of the submit check. |
| caps-fermi-literal | FIXED | `_keep_terms`: a Float term of exp's argument stays inside the exp from size 1 on (300 before). |
| caps-nan-later | FIXED | `solve_trajectory` says which of V and V' is undefined, at which phi and after how many e-folds. The run fails with that text as `INVALID_INPUT`. |
| caps-nits | FIXED | The two linter shapes and a third one; a large exponent with symbols on a positive number is written as the `exp` it is; our own message for a number Python will not print; the statements in `W1-r5-caps.md` and its evidence. |

### Recorded text that was wrong

- **phys5-docstrings:** "on the `fast` and `standard` bands the counterterm is under 1e-4 of each bracket" (round 5 verifier). Measured: at most 4.4e-5 on `fast`, but 9.9e-4 at the top of `standard` and 0.095 at the top of `high`. `v4_route.py` said "2e-7 to 4e-5" of "the pipeline's bands", which is `fast` only. The conclusion (S6 measures the band's cut-off there) holds: the integrand still grows as k\*\*2.6 to k\*\*2.9 at the edge.
- **d23-h2-constant:** four tests, not three.
- **caps-random-verdict:** it did not need a potential near a limit in any visible sense. `sin((53*P**-33)**A*(1 + (53*Q**-33)**A*(1 + phi)))` with two 30-digit primes has 104 characters; in eight tries it was accepted three times and refused five.
- **caps-nits:** of the "three statements in lanes/W1-r5-caps.md", two are there (355 widths, twice, and "8 payloads … with the value of their formula"); the third, 6e-153, is in the evidence file. The notes' line counts were out of date, too. The "two linter shapes" are three: an indentation split by a backslash was also read differently.

### Decisions by build

6. **Sympy's assumption queries have a fixed order inside a custom potential's build and compile: alphabetical, with "composite" and "prime" last.**
   - Why: sympy shuffles them. Whether the query that needs a primality test of a merged base came up was chance, so a potential could pass at submit and be refused in the worker (Decision-by-build 101, F3). With those two last, most are decided before the test is needed: every potential tried that was accepted in some random order is accepted now.
   - Cost: it replaces `sympy.core.assumptions.shuffle`, on the compiling thread and inside the block only. If a sympy release drops it, the import fails and the test says so.
   - Pinned by: `backend/tests/test_w2_res_science.py::test_a_potential_near_a_limit_has_one_verdict`, `::test_the_order_of_the_queries_is_sympys_own_outside_a_potential`.
7. **A run's own compile has five times the submit check's CPU limits (10 s and 20 s).**
   - Why: the check has already held the same work to 2 s and 4 s; a slower worker must not refuse it. The limit still ends a hang.
   - Pinned by: `::test_a_run_s_own_compile_has_five_times_the_cpu_time_of_the_submit_check`.
8. **A Float term from ±1 on stays inside exp.** Extends decision 24 of `W1-r5-caps.md`, which kept it from ±300 on. Below 1 the split moves the overflow by less than one unit of the argument, and an exact term could need more digits than a constant may have.
   - Pinned by: `::test_a_step_written_with_numbers_is_the_step_with_parameters`, `::test_v_prime_is_a_number_up_to_709_widths_from_the_feature`.
9. **A potential that is undefined only where the run arrives later is still accepted, and the run ends with the cause.**
   - Why: where the field goes is known only by running it. A trial step of the solver past an edge does no harm, so V is not checked beyond the path the field takes.
   - Pinned by: `::test_a_run_that_meets_an_undefined_potential_says_where`, `::test_a_potential_undefined_only_below_the_end_of_inflation_runs`.
10. **`b**x` with a positive number b and a large exponent x that has symbols is `exp(x*log(b))`,** with exp's limits instead of the cap of 64. For any other base the cap stays, and the message says how the size is counted.
    - Pinned by: `::test_a_large_exponent_with_symbols_is_the_exp_it_is`, `::test_an_exponent_within_the_cap_and_a_number_s_exponent_are_as_before`.

### Corrected tests

6. `packages/qcompass-core/tests/test_m13_pyscf.py::test_h2_sto3g_fci_matches_reference` and `packages/qfull-chemistry/src/qfull_chem/audit/test_s_chem_1.py::test_h2_sto3g_fci_within_1e_minus_8`
   - Old: `_H2_FCI_HARTREE = -1.1372744`, `assert abs(energy - _H2_FCI_HARTREE) < 1e-3`.
   - New: `_H2_FCI_HARTREE = -1.137283834`, `… < 1e-8`.
   - Proof: at R = 0.74 Å, which both use, the independent calculation gives -1.1372838345 and PySCF agrees to 1e-9. At R = 0.741 Å it gives -1.1372744055, the old number. The old tolerance hid the difference of 9.4e-6 Ha; the second test's name promised 1e-8.
7. `packages/qfull-chemistry/tests/test_sim_protocol.py::test_validate_returns_summary`
   - Old: `reference=-1.1372744`, `assert summary["relative_error"] is not None`.
   - New: `reference=-1.137283834`, `assert summary["relative_error"] < 1e-8`.
   - Proof: as 6; tightened.
8. `packages/qfull-chemistry/src/qfull_chem/audit/test_s_chem_3.py::test_n2_ccpvdz_ccsd_t_in_band`
   - Old: `_LITERATURE_BAND_HA = (-110.0, -108.0)`, `assert lo <= energy <= hi`.
   - New: `_COMPUTED_HA = -109.279123`, `assert abs(energy - _COMPUTED_HA) < 1.6e-3`.
   - Proof: tightened from 2 Ha to 1.6 mHa. The band's credit could not be sourced (W1-g1-cite).
9. `backend/tests/test_domain_result_labels.py`, `KINDS`: `-1.1373` ("Szabo and Ostlund's full CI") at 1e-4 → `-1.137283834` at 1e-6 for the two chemistry rows. Tightened.
10. `src/lib/__tests__/potentialValidator.test.ts`, "strips in linear time, whatever whitespace is inside the snippet"
    - Old: `const started = performance.now(); … expect(performance.now() - started).toBeLessThan(400)`.
    - New: `const started = process.cpuUsage(); … expect((user + system) / 1000).toBeLessThan(400)`.
    - Proof: the wall time of the same work was 448 ms in a full run at a load of 12 on four CPUs, and 137 ms on its own. The limit is unchanged. The quadratic version it was written against (`12f8b50`) takes 1,959 ms of CPU and fails.

### Removals with replacement

- `potentials._keep_large_term` and `_LARGE_EXP_TERM` → `_keep_terms` and `_KEPT_EXP_TERM`.
- `potentials._POWER_TOO_LONG` → `_too_long`, which names the limit that was hit.
- `x.db`, an empty file a test run had left and `69a82e0` committed by mistake: deleted, nothing used it.

### What others need

- **P1-07** closes phys5-budget. S5's tolerance and S9's value change with it, and the word "nominal" goes.
- **res-frontend**: `src/types/qcompass.ts:101` has "FCI -1.137274 Ha (chemical accuracy)" as an example in a comment. At 0.74 Å it is -1.137284.
- **The ledger**: Decision-by-build 33's docstring residual is closed. Decision-by-build 101 lists the limits; 6 to 10 above change them.

### Remaining

- phys5-budget, for P1-07.
- **What float64 hides, unchanged:** a number that underflows inside a formula is 0 there. `(53*P**-33)**A` is 0 in the run, though its value is 0.11 at A = 1e-3; `sin` of a number beyond about 1e16 has no correct digit. Both were accepted before. `W1-r5-caps.md` ("An overflow float64 hides") describes the class.

## The repair after the verification

The verifier's two MEDIUM findings and one LOW are fixed; each has tests that fail
on `2430eb3`. Numbers: `docs/build/evidence/W2-RES-API.md`, "The repair".

| Finding | State | What changed |
|---|---|---|
| 1, MEDIUM: of two JWTs on two lines only the first was redacted, a regression from ops5-redaction | FIXED | `_redact_jwts`. The parts between the dots do not line up with the tokens when several follow each other, so whatever begins like a JWT and has a payload is taken out with the two parts after it. A key that is wrapped over lines ends where the next one begins. A token right after an escaped line break (`\n` in JSON inside a string) is found too; the base missed that. |
| 2, MEDIUM: the check at submit took 5 s of the API's CPU for 7.5 kB, and a refused problem costs no run | FIXED | PySCF reads the basis set once for each different symbol, and to PySCF every label (`Rn1`, `Rn2`) is one. `build_molecule` removes the labels first and accepts at most ten different elements or ghost atoms, so the worker's builds are cheap as well. The build stays in the API's process: 0.14 s at most, against about a second to start a confined child. |
| 2, the class | FIXED | The other six domains were measured with bodies at the size limit. The check itself was cheap, but the answer named every problem: 7 s and 60 MB for 1 MB of wrong edges, on the base too. An answer names 100 and counts the rest. |
| 3, LOW: two atoms almost in one place passed the check | FIXED (same lines) | `build_molecule` asks PySCF for the nuclear repulsion, which has the limit every method meets. |
| found here, LOW: a basis name that is the name of a file in the working directory was opened, and its numbers evaluated | FIXED (same function) | `_names_a_file`. Nothing a tenant writes lies there, but `molecule.py` said it could not happen. |

**Not fixed (LOW and NIT, no line of theirs was touched):**

- LOW, phys5-budget: `eta_B.refusal` says "uncertainty budget 0.00559 exceeds 0.005" without the word "nominal" (`m7_infer/pipeline.py`, `eta_B_refusal`). P1-07 changes that sentence with the number.
- NIT: saving a scan that holds half a surrogate pair is refused with a message about nesting (`qcompass_routes.py`; use `unusable_json`'s reason).
- NIT: the record for S6 in `citations.json` says that the check measures the remainder of the adiabatic subtraction; the corrected docstring says it mostly measures the band's cut-off on `fast` and `standard`.

### Decisions by build

11. **A geometry may have at most ten different elements or ghost atoms, and labels are dropped.**
    - Why: the API builds the molecule at submit, and the time that takes is the number of different symbols times the time to read a basis set (up to 0.02 s). One basis set is used for all atoms, so a label changes nothing: of 2,500 random geometries, 1,497 give the same charges, coordinates, overlap and kinetic integrals and nuclear repulsion as before, bit for bit, and 1,003 are refused with the same words as before.
    - Cost: a molecule with eleven or more elements is refused at submit, with a message that says so. `X.e` is refused as well: PySCF gives it xenon's basis set and no charge.
    - Pinned by: `packages/qcompass-core/tests/test_molecule.py::test_the_most_expensive_molecule_is_cheap_to_build`, `::test_a_label_changes_nothing`; `backend/tests/test_w2_res_api.py::test_no_problem_is_expensive_to_check`.
12. **An answer names at most 100 problems of one payload and says how many more there are.**
    - Why: a body of 1 MB can have half a million, and a refused request costs the caller nothing.
    - Pinned by: `::test_an_answer_names_a_hundred_problems_and_counts_the_rest`.

### Corrected tests

None. Cases were added to `IMPOSSIBLE` and to `test_redaction_takes_linear_time`.

### Removals with replacement

- `store._redact_jwt` → `_redact_jwts`.
