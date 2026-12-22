# W2, lane res-backend (`build/w2-res-backend`)

Base `3accb5a` (`build/w2-integration`).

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
`test_request_text_is_not_code.py` here are that branch's files, byte for byte
(`7d8931c`), with the review's two changes: a number pattern without quadratic
time, and comments after an atom. This branch adds the check at submit
(`check_molecule`) and the other models' limits.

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
| ops5-redaction | FIXED | Upper case, percent-encoding (any number of characters, up to three times), line breaks and what `json.dumps(default=str)` writes. Also linear: 128 kB of `-eyJaaaa` took 3.7 s. |
| phys5-budget | labelled (P1-07 closes it) | The number is shown in three places: S9's value, S5's tolerance and `eta_B.budget` in the API. Each now says it is nominal. `UncertaintyBar` would show it, but no page uses that component. |

**g1res-model-limits, what is refused at submit now** (each used a run and
ended in "internal error", or gave a number for a problem that does not exist):
an OTOC site off the chain; a Hubbard lattice with a side below 1; an electron
number beyond 2 per site; a MIS edge to a node that does not exist; an odd
Majorana count; a negative seed where NumPy draws with it; NaN or infinity in any
number; a basis PySCF does not have, or has not for an element; an atom that is
no element; two atoms in one place; a charge or spin the electrons cannot have;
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

None of the sixteen. The first submit of a chemistry problem imports PySCF in the API process (about a second, in a thread) where it is installed; where it is not, the worker makes the same check.
