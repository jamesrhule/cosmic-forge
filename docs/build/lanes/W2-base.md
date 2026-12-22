# W2 lane base (`build/w2-base`)

Cut from `build/w2-integration` @ `3accb5a`. The wave's shared-file owner.

## W2-BASE-DB: the database residuals of Gate 1

Evidence: `docs/build/evidence/W2-BASE-DB.md`.

| Residual | State | What changed |
|---|---|---|
| db1-claim-admin | CLOSED | `20261222100000_qcompass_named_first_admin`: `claim_admin` gives the role only to an address the operator put in `public.first_admin_nominees` |
| db1-invite-rejoin | CLOSED | `20261222100100_qcompass_membership_ends_invitation`: a membership that starts or ends deletes that user's pending invitation to the tenant; a member cannot be invited |
| db1-rls-matrix | CLOSED | `test_db_privileges.py` compares row-level security for every table and view in `public`, and grant options |
| ops5-backfill-reapply | CLOSED | `20261130100000` and its down, edited in place (decision 3) |
| ops5-forged-wording | CLOSED (wording) | comment of `20261130102000`, docstrings of `check_forged_rows` and two tests |
| ops5-seed-warnings | CLOSED | the seed prints the warning counts when it reads them |
| ops5-role-test | CLOSED (test only) | the branch was right; it now has a test |

### Where the recorded text was wrong or short

- **db1-claim-admin, "after a refused seed".** Not only then: every project that is not seeded had the open window, and `deploy.yml` seeds staging only. The fix does not depend on the seed.
- **"claim it from the page".** `/login` sends a signed-in user on at once, on `main` too (`e1b9317`), and the claim button needs a signed-in user. So the form was reachable only through `/login?again=1`, which exists since W1. The runbook (`docs/audit.md`) told people to open `/login` while signed in; it now gives the link that works, and `claimAdmin.test.tsx` drives it.
- **ops5-backfill-reapply** names runs only. The same re-application also cancelled the API's queued and running jobs (LEDGER, "[R5-OPS merged]", says so). Both are covered.
- **ops5-forged-wording.** The caveat of Decision-by-build 52 holds: a probe made such a row without forging anything (evidence).
- `test_db_privileges.py` also let a grant WITH GRANT OPTION pass (G1-DB verifier, never recorded as a residual). Closed with the same check.

### Decisions (proposals for a Decision-by-build number)

1. **The operator names the first admin by address, in a table only the database's owner can write.**
   - *Decision.* `public.first_admin_nominees(email, named_at)`: RLS on, no policy, no grant to any API role, `service_role` included. `claim_admin(_email)` keeps its signature and every condition it had (own confirmed address, no admin yet) and also needs the name. A claim deletes the name. Nobody is named by the migration.
   - *Why.* An address can be named before the person signs up, and it is what the page asks for. The name is used up so that an admin who loses the role does not take it back when no other admin is left. The seed names nobody: when it refuses an account that already has the admin's address, naming that address would hand the role to whoever registered it, which is what the refusal prevents (Decision-by-build 65). `docs/audit.md` says so.
   - *Pinned by.* `backend/tests/test_db_w2_residuals.py`: `test_a_confirmed_user_nobody_named_does_not_become_the_first_admin`, `test_the_person_the_operator_named_claims_admin_from_the_page`, `test_a_name_gives_nothing_while_there_is_an_admin_or_without_a_confirmed_email`, `test_only_the_databases_owner_names_or_reads_a_name`, `test_the_runbook_names_the_first_admin_the_way_the_database_does`; `src/lib/__tests__/claimAdmin.test.tsx`.
2. **An invitation never outlives a membership, and a member is not invited.**
   - *Decision.* A trigger on `tenant_members` (insert and delete, `SECURITY DEFINER`) deletes that user's pending invitation to that tenant. The policy "admins invite members" also refuses someone who already is a member.
   - *Why.* A trigger covers every writer: the page, `AuthStore.add_member`, a cascade, SQL by hand. Inviting a member did nothing (accepting said true and left the role as it was); owners and admins change a role on the membership.
   - *Pinned by.* `test_a_removed_member_does_not_come_back_through_an_old_invitation`, `test_an_invitation_made_while_someone_was_a_member_ends_with_their_membership`, `test_the_service_adds_a_member_without_rights_on_the_invitations`, `test_a_member_is_not_invited_and_a_removed_one_can_be_invited_again`.
3. **`20261130100000` is edited in place, and it judges by the enqueue event once.**
   - *Decision.* With its bookkeeping tables in place, running the file again does nothing. Its down lists the ids of the 'api' runs and the queued or running jobs it had left standing, in `public._qcompass_origin_verified_20261130100000` (RLS on, no grant). Applying it again skips those, judges every other row by its event as before, and drops the list. The first application is unchanged.
   - *Why.* A later migration cannot change what this file does when it is run again. As with Decision-by-build 54, it has never been applied anywhere: `qcompass-staging`'s `DATABASE_URL` has no value yet (PROGRESS, BLOCKED-ON-JAMES). After its guards no client can create an 'api' run or a job, so what stands when it is rolled back is the API's. Rows planted while older migrations are rolled back too are still caught, because they are not on the list.
   - *Pinned by.* `test_running_the_origin_fix_again_changes_nothing`, `test_rolling_the_origin_fix_back_and_forth_keeps_api_runs_and_catches_planted_ones`, `test_what_the_down_hands_over_is_closed_to_every_api_role`, and the unchanged assertions of `test_security_gate1_round5_ops.py`.

### Corrected tests

Coverage is kept or raised in each. No test was removed.

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_security_gate1_g1db.py::test_the_first_confirmed_user_claims_admin_with_a_real_token`, now `test_a_named_confirmed_user_claims_admin_with_a_real_token` | `assert _claim(db, ada, "ada@example.test", "ada@example.TEST") is True` for a user nobody named | the same call `is False` first; after the operator names her, `is True` | it asserted db1-claim-admin as correct |
| `test_security_gate1_g1db.py::test_an_unconfirmed_user_never_claims_admin_whatever_the_token_says` | nobody is named | all three addresses are named; the assertions are unchanged | without names the refusal would no longer show that confirmation is what decides |
| `test_security_gate1_g1db.py::test_the_email_source_migration_is_reversible` | the claim after re-applying: `is True` for a user nobody named | the same, after naming her | same as the first |
| `test_security_gate1_round5_ops.py::test_r5_origin_fix_down_restores_20261102120000s_outcome` | a run `qc_marked` without an event, inserted while the fix was applied: after a down and an up, `origin == "client"` | that run (now `qc_since`): `origin == "api"`. `qc_marked` is inserted after the down, where 20261102120000's backfill leaves its rows, with every old assertion | a run written after the fix is the API's. The old fixture is exactly ops5-backfill-reapply's case, and the test asserted the defect |
| `test_security_gate1_round5_ops.py::test_r5_only_the_enqueue_event_is_api_evidence` | the eight runs are inserted before the down | after the down; the assertions are unchanged | same |
| `test_db_privileges.py::test_the_migrations_are_idempotent` | re-runs `202612211*.sql` | re-runs every file from 2026-12-21 on | tightened: later migrations were not covered |
| `test_staging_db.py::test_seed_refuses_a_job_filed_under_another_tenant_at_any_time` | docstring "is forgery-only" | docstring only | ops5-forged-wording |

### Removals with replacement

- The open first-admin claim ("any confirmed user while there is no admin"): replaced by the named claim. The down restores it.
- Inviting someone who already is a member (it had no effect): replaced by "admins change member roles", which exists.

### What others need

- **Frontend lane, `src/routes/login.tsx` and `src/lib/auth.tsx`** (they are being edited there, so not touched here). The page's words are out of date; the calls are right:
  ```diff
  --- a/src/routes/login.tsx
  -        description: "You must be signed in with that exact email.",
  +        description:
  +          "It works only for the person the operator named, signed in with that exact, confirmed email, while there is no admin yet.",
  @@
  -                After signing in, paste your exact email to grant yourself the admin role (one-shot,
  -                idempotent).
  +                For the person the operator named as the first admin: once signed in, enter your
  +                exact email to take the admin role. It works once.
  --- a/src/lib/auth.tsx
  -  /** First-user admin bootstrap: caller must be signed in with this email. */
  +  /** First admin: the caller is signed in with this email and the operator named it (docs/audit.md). */
  ```
  Keep the summary "First-user admin claim", the placeholder and the button "Claim": `claimAdmin.test.tsx` and the runbook use them. Keep `/login?again=1` showing the form to a signed-in user.
- **P4-06 (accounts page).** Inviting someone who already is a member fails with a row-level security error; offer a role change instead. A pending invitation can disappear when the person becomes a member another way.
- **Any lane adding a migration.** After `20261222100100`. A new table needs row-level security on, or `test_db_privileges.py` fails; a view is reported as "off" until its guard is stated there.

### Remaining

- Nothing here ran against a real Supabase project. No contact with staging or production.
- Naming an address trusts whoever holds that account. Supabase Auth lets anyone register an address first; if its owner then confirms it, the registrant's password still works. That is so for every account on the site; for the admin it is why the seed creates its own account. The runbook warns about the case the seed detects.
- The down of `20261222100000` reopens the claim to any confirmed user. Its header says to have an admin first.
- An admin who was made one through the open claim keeps the role (R13). None can exist on the product database, which has never been migrated. `docs/audit.md` has the query that lists them.

## W2-BASE-SHARED: the files Wave 2's lanes share

Evidence: `docs/build/evidence/W2-BASE-SHARED.md`.

| Item | State | Where |
|---|---|---|
| 1. One environment, Wave 2's extras | done | `pyproject.toml`, `backend/`, `packages/*/`, `workers/pyproject.toml`, `uv.lock`; `backend/tests/test_shared_environment.py` |
| 2. `gpl-runners/` | done, healpy as the example | `gpl-runners/README.md`, `qcompass_core.gpl_runner`; `test_gpl_runner.py`, `test_gpl_boundary.py` |
| 3. Five CI jobs, not required | done; they first run on GitHub at the wave's PR | `.github/workflows/ci.yml` |
| 4. Optional wire fields | done, all null | `domain.py`, `api_models.py`, `src/types/domain.ts`, the SDK; `test_run_result_optional_fields.py` |
| 5. Migration timestamps | below | |
| 6. critic-evidence-fields | CLOSED | the eight evidence files, `backend/tests/test_evidence_fields.py` |
| critic-python-audit | CLOSED | `scripts/python_audit.py`, `test_python_audit.py`; orjson is no longer a dependency of ours |
| critic-docs-build | CLOSED | job `docs site`, `mkdocs.yml`; `test_docs_site_scripts.py` |

### Migration timestamps

`20261222150000` is taken (`qcompass_dead_letter_incident`, lane res-backend). Each has its down file; a new table needs its grants
and its row in `test_db_privileges.py`. Take the next free second of your own block if you need one more; leave an unused one unused.

| Timestamp | Name | Lane, ticket |
|---|---|---|
| `20261223100000` | `qcompass_qpu_jobs` (with the spend ledger) | router, P2-01 |
| `20261223100100` | `qcompass_cost_reconciliation` | router, P2-02 |
| `20261223100200` | `qcompass_calibration_live` | router, P2-03 |
| `20261223110000` | `qcompass_viz_timelines_baked` | viz, P4-04 |
| `20261223110100` | viz, second | viz, P4-05 |
| `20261223120000` | physics, if one is needed | physics, physics-gw |
| `20261223130000` | inference, if one is needed | inference, P1-09 |
| `20261223140000` | science, if one is needed | science |
| `20261223150000` to `20261223159999` | the gate's fixes | coordinator |

### The extras

`ucgle_f1` unless named. Everything is in one lock; one environment can hold all of it except `hydra`.

| Ticket | Extra | Brings | In CI's jobs now |
|---|---|---|---|
| P1-05 | `boltzmann` | ulysses 3.0.2 | no: importing it breaks the suite until P1-05 guards the import (below) |
| P1-06 | `cosmo` | camb 2.0.5 | yes |
| P1-09 | `infer` | bilby 2.8.2, dynesty 3.1.0 | yes |
| P1-11 | root group `book` | sphinx 9.1.1, myst-nb 1.4.0, sphinx-book-theme 1.4.0 | no: only the book's job needs it |
| P1-13 | `jax` | jax 0.12.0.1, diffrax 0.7.2 | no: `compile_potential` computes with JAX when it can import it, so every test would leave the NumPy path that ships (decision 12) |
| P2-01 | `qcompass-worker[qpu]` | every provider SDK, ionq-core 0.2.0 among them; moto and flask in the router's `dev` | no |
| P2-04 | `qcompass-router[transforms]` | five Qiskit addons, pytket 2.18.6, pytket-qiskit 0.79.0 | no: Qiskit makes qfull-condmat's placeholder path reachable; P2-04 guards it first (R7) |
| P2-05 | `ft` of `qcompass-core`, `qcompass-router`, `qcompass` | qdk 1.35.0 | yes |
| P2-06 | `tn`, `afqmc` of `qcompass-core` | quimb 1.15.0 with cotengra 0.7.5 and networkx; ipie 0.7.1 | yes |
| P4-03, P4-04 | `package.json` | 3dmol 3.0.0; zarrita 0.7.7, @zarrita/storage 0.2.1 | yes |
| P4-05 | root group `dev` | pytest-mpl 0.19.0 | yes |

Left out:

- **classy.** Its licence is LGPL-3.0-or-later since 3.4.5.0, so R11 now allows it. It has no Linux wheel: every CI job would
  compile it. PLAN calls it optional, and CAMB's own spectra are P1-06's check.
- **CosmoGW, PTAfast, GWBird, PyTransport, block2, Cobaya, DVC.** GPL, or they need a GPL package: `gpl-runners/` only.
- **moto's `server` extra.** It adds a dozen packages for services nobody uses here; `moto[s3,sts]` with flask runs the local server.
- **RunConfig input uncertainties (P1-07).** A field the API accepts and ignores would mislead whoever sets it. It comes with the code
  that reads it.

### Decisions (proposals for a Decision-by-build number)

4. **hydra-core is an extra of its own; the backend, the worker and every provider SDK share one environment.**
   - *Decision.* `ucgle_f1` keeps `omegaconf>=2.3` and loses `hydra-core`, which is now `ucgle_f1[hydra]`. The lock's conflicts are
     between that extra and the extras that pull Braket; the conflicts of `ucgle-f1` and `qcompass-worker` themselves are gone.
     `qcompass-worker[qpu]` pulls every provider SDK.
   - *Why.* Nothing imports hydra-core. Its latest stable release pins antlr4 4.9.*, Braket pins 4.13.2. OmegaConf 2.4.0 needs no
     antlr4. Correction 3 says "the qpu worker image without Hydra/omegaconf": the image has no Hydra and keeps OmegaConf, which
     no longer stands in Braket's way. The purpose, Braket in production, is met.
   - *Pinned by.* `test_shared_environment.py`: one export with all of it holds one antlr4 (4.13.2) and no hydra-core; `hydra` with
     `braket` is refused.
5. **`cotengra<0.8` in the lock, instead of a patch in the quimb adapter or a conflict between `tn` and `lightning`.** pennylane
   pins autoray 0.8.4. quimb's DMRG for LiH is then not done after 90 s on cotengra 0.8.0, 0.8.2 and 0.8.3 (the scouting probe also
   saw a crash), and takes 6 s on 0.7.5, within 1e-10 Ha of FCI. P2-06 needs neither the patch nor the conflict the scouting pass
   proposed.
6. **The book is built with Sphinx, MyST-NB and the book theme, without Jupyter Book's wrapper (R10 substitution).** jupyter-book
   1.0.4.post1, the last release that runs MyST-NB, needs Sphinx 7 and docutils 0.21, which has GHSA-c3cf-rq9c-2hg9 (high). The
   required dependency review refuses that release as an addition: checked on this branch's real dependency graph at `4c17f29`.
   This is not a cure for the advisory. The docutils 0.22.4 that Sphinx 9.1 needs has it too; it passes because `main` already locks
   it, and it is a reviewed exception (only the book's own source reaches docutils). Version 2 is a rewrite on Node without MyST-NB. The
   engine and the page format are the same; a book page with an executed cell that imports the engine builds with `-W`.
   `docs/book/conf.py` takes `extensions = ["myst_nb"]`, `html_theme = "sphinx_book_theme"`,
   `nb_execution_raise_on_error = True`; the command is `sphinx-build -W -b html`.
7. **One client for GPL tools, in `qcompass_core.gpl_runner`.** `qcompass-core` is the lowest layer, so the engine and every plugin can
   use it. The runner says its versions first and the client compares them before any work. The process gets no variable but
   `PATH`, the locale and the thread counts, and its group is killed at the time limit. The fallback answers only for a tool that is
   missing; a tool that is there and fails is an error, so a broken installation is not hidden behind a label. Callbacks are in
   the protocol because P1-09's sampler needs the engine's likelihood. *Pinned by* `test_gpl_runner.py` and `test_gpl_boundary.py`.
8. **The known-gap job is green while the gap is open as recorded, and red when anything else happens.** Decision 23 says the test
   fails truthfully and runs every time; LOOP §5.1 wants CI green at a gate. So the test fails, and the job reports that failure as a
   warning, in its summary and as a JUnit artifact, and passes. It fails when the test passes (the deselection must go), breaks before
   its assertion, is skipped or is not found. *Pinned by* `test_known_gap_job.py`, which also fails if anything else is deselected.
9. **The advisory audit reads every lock from PyPI, not one environment.** uv's own `uv audit` is experimental and asks osv.dev, which
   this machine cannot reach. PyPI's record has no severity, so every advisory fails unless `python_audit_exceptions.toml` names it with
   a reason that starts with GitHub's severity. Eight are named; one is critical and two are high (orjson, no fixed release), one is
   high (docutils). Only pillow (moderate) is in an image. An exception fails when PyPI lists another fixed release or the package
   leaves the locks.
10. **The site's nav lists only pages that exist.** Fifteen pages were promised and none was written; P6-02 owns them and their list is a
    comment in `mkdocs.yml`. Package READMEs were not pulled in: the backend's names the papers Decision 23 keeps off the site.
11. **The wire fields.** `EtaB.budget_components` is a list of `{id, term, value, note}`, so that a component that could not be
    computed (value null) and an input taken as exact (note) are both visible. It is beside `budget`, not in it: every value of
    `eta_B.budget` is a number, which `test_a_diverging_run_is_refused_not_an_overflow_error` pins. `EtaB.path`, `path_version`, `washout_factor` and `z_i`
    are P1-05's. `RunSpectra.detectors`, `pta` and `cmb`, and `SgwbSpectrum.P_T`, `f_reh_Hz` and `f_end_Hz` are P1-06's.
    `VisualizationResponse.status` and `manifest` are P4-04's. A ticket that fills one takes it out of `UNFILLED` in
    `test_run_result_optional_fields.py`.
12. **CI's environment is what the CPU image ships, plus extras that change nothing until a ticket uses them.** `infer`, `cosmo`, `tn`,
    `afqmc` and `ft` are in `UV_SYNC` now, so P1-06, P1-09, P2-05 and P2-06 need no edit there. `boltzmann`, `transforms` and `jax` are not:
    each switches a code path by being importable. The ticket that uses an extra adds it to `docker/Dockerfile.cpu`. Today the CPU
    image only loses hydra-core, antlr4 and orjson, moves from OmegaConf 2.3.1 to 2.4.0 and sets the telemetry variable. *Pinned by* `test_ci_tests_with_every_extra_the_image_ships`.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_v2_eta_B_within_10_percent` (new, `tests/unit/test_v2_known_gap.py`) | did not exist | fails on its own assertion; `--deselect`ed in `backend (slow audits)`, run by `known gap (V2 eta_B)` | JAMES DECISION 23. The ratchet counts the deselection, so **LEDGER "Corrected tests" must name this test** (text under "What others need") |
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | 12 jobs; no `allow-dependencies-licenses` | the same 12 jobs and the five new ones; the exact list of six packages | the item adds both; still an exact comparison |
| `test_plan_limits.py::test_api_returns_machine_readable_429` | `from tests.test_worker_queue import H2` | `from test_worker_queue import H2` | pytket-qiskit and pennylane install a package named `tests`, which hides ours; assertions unchanged |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `hydra-core` from `ucgle_f1`'s core dependencies | the extra `ucgle_f1[hydra]` |
| `orjson` from `ucgle_f1`'s core dependencies | nothing: no code imports it, and it has four advisories without a fixed release |
| `jupyter-book`, `myst-nb` from `ucgle_f1[dev]` | the root group `book` (decision 6). The locked pair (jupyter-book 2 with MyST-NB) did not work together and nothing used it |
| `quimb[tensor]` in three packages | `quimb`: 1.15.0 has no such extra (uv warned about it on every lock) |
| 15 nav entries of `mkdocs.yml`, three links in `docs/qcompass/index.md` | links to pages that exist; the list for P6-02 is in `mkdocs.yml` |

### What others need

- **Coordinator, LEDGER "Corrected tests" (required).** `scripts/loop_invariants.sh` fails on the ratchet, and only on it, until this
  entry exists:

  > - **[W2-BASE-SHARED, 2026-12-22] `test_v2_eta_B_within_10_percent` is new and is deselected in the required slow-audit job (JAMES
  >   DECISION 23).** Not a corrected assertion: nothing that ran before is switched off. The test (`backend/tests/unit/test_v2_known_gap.py`)
  >   is PLAN P1-08's, fails truthfully (the engine refuses η_B: the UV end of the band carries 0.427 of n_L at `high`), and runs every time
  >   in the non-required job `known gap (V2 eta_B)`. `backend/tests/test_known_gap_job.py` fails if anything else is deselected or if the
  >   two ids differ. The deselection goes when P1-08 closes the gap.

  The licence gate also wants a ledger entry for its new exception, `python:dynesty` (MIT; its wheel's `licenses/LICENSE`, no licence
  field in METADATA).
- **Reviewer, R11: `qiskit-addon-mpf` 0.3.0.** GitHub's dependency data calls it `Apache-2.0 AND GPL-3.0-only`. Its metadata, LICENSE
  and all 51 source files say Apache-2.0. The GPL is one sentence in its README about TeNPy's licence before 1.0.4; the lock has TeNPy
  1.1.1 (Apache-2.0). The dependency review accepts the expression, because its deny list matches single licences.
- **P1-05.** Installing `boltzmann` stops the whole backend suite at collection: importing ulysses 3.0.2 raises `SyntaxError: invalid
  escape sequence '\m'` under the suite's warnings-as-errors, and `except ImportError` does not catch it. Import it lazily and guarded,
  then add `--extra boltzmann` to `UV_SYNC` in `ci.yml` and to `docker/Dockerfile.cpu`.
- **P1-06.** Add `--extra cosmo` to `docker/Dockerfile.cpu` with the NOTICE Decision-by-build 3 asks for. healpy's runner is the pattern
  for the GW tools; `pkg:pypi/cosmogw` is already allowed in the dependency review. PTAfast and GWBird are MIT themselves and need no entry.
- **P1-08 owns `tests/unit/test_v2_known_gap.py` now.** If the test moves or is renamed, change its id in both `ci.yml` jobs;
  `test_known_gap_job.py` says if one was missed.
- **P1-09.** Cobaya's runner is a `gpl-runners/cobaya` with callbacks (`runner_io.call("loglike", …)`); `py-bobyqa`, `pygit2` and `grandalf`
  are already allowed. DVC is a command line, not a JSON tool: give it a directory there for its lock and call its own executable.
- **P1-10.** The job `physics-verify` runs `python -m physics.sympy_harness verify` once `physics/sympy_harness` is on the branch; until
  then it says that nothing was verified. The three lines of the `if` can go after the merge.
- **P1-11.** Decision 6. Its job: `uv sync --frozen --all-packages --extra qcompass --extra viz --group dev --group book`.
- **P2-01.** The qpu image: `uv sync --frozen --no-dev --all-packages --extra qcompass --extra viz --extra qpu`. All eight SDKs and
  `ucgle_f1.worker` import in one environment.
- **P2-04.** `qiskit-addon-aqc-tensor` 0.3.2 is its final release: importing it warns that it was renamed to `qiskit-aqc` (0.4.0,
  Apache-2.0). PLAN's name is locked; whether to follow the rename is that ticket's R10 decision. Then add `--extra transforms` to
  `UV_SYNC` and the image, with the guard on qfull-condmat's placeholder. The image then has orjson through qiskit-ibm-runtime: review
  its four entries in `python_audit_exceptions.toml`.
- **P2-05.** `QDK_PYTHON_TELEMETRY=none` is set in CI and in both images. Set it before the import in the adapter too: with the
  variable unset the library tried to reach Microsoft from this machine as soon as it was imported.
- **P2-06.** `gpl-runners/block2`; `pkg:pypi/block2` is already allowed. Decision 5 makes the adapter's autoray workaround unnecessary.
- **P1-13.** Its CPU proof needs a job of its own with `--extra jax`; do not add it to `UV_SYNC`. With JAX installed, M2's
  `compile_potential` uses JAX for every potential (`potentials.py`, "Prefer JAX backend"), and the import counts against the 10 s limit
  of the submit check: under load two of the time-limit tests of `test_r5_caps_round3.py` failed there and pass without JAX.
- **Lane res-backend, LOW.** With `ucgle_f1[highprec]` (gmpy2, python-flint) sympy and mpmath use other number types. Six tests of the
  custom-potential limits then fail (five in `test_r5_caps_potential_bounds.py`, `test_a_measured_size_is_tight`), and `mu*tanh(phi**r)`
  runs past 30 s of CPU instead of being refused. No image and no CI job installs that extra. Either make the limits hold there or
  refuse custom potentials when it is installed.
- **Everyone.** `scripts/gen_sdk_types.sh` after the merge, not a hand-merge of the two generated files.
- **Lane res-backend, LOW: `test_r4_3_one_tenant_cannot_hold_every_slot`** holds a compile for 4 s inside a 10 s limit of wall time. On
  a machine at a load of 27 it fails, on the base commit too. `tests/potential_child.py` counts CPU time for that reason.
- **Frontend lane, LOW: `strips in linear time, whatever whitespace is inside the snippet`** allows 400 ms of wall time and takes 450 to
  620 ms in a full local run (211 ms alone). Comparing two lengths would show "linear" without a clock limit. Not touched here (R4).

### Remaining

- **`scripts/loop_invariants.sh` exits 1 until the ledger names the deselected test** (first item of "What others need"). With that entry
  added in memory the ratchet finds nothing; the other eight checks pass.
- The five jobs have not run on GitHub: `ci.yml` runs on pull requests and `main`. Each command was run here.
- The images were not built here (no Docker daemon). The CPU image's package list was compared: it loses hydra-core, antlr4 and orjson
  and has OmegaConf 2.4.0.
- `physics-verify` verifies nothing until P1-10 is on the branch, and says so.
- P1-08's gap is open, as recorded: no η_B is published on the V2 configuration.
