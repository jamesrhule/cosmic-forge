# W1 Gate 1 lane G1-OPS (`build/w1-g1-ops`)

Base `e050a34`. Findings: `r2-capabilities-9`, `critic-verdict-workflow`,
`critic-cuda-build`, `d23-preprint-release` (MEDIUM), `r2-capabilities-15`,
`r2-capabilities-17`, `sec-api-3` (LOW), `r16-claims-4`, `sec-api-4` (NIT).
All were reproduced; none was wrong. `d23-preprint-release` had been fixed by
the Decision 23 lane (`9a7a645`), which this branch contains. The other eight
are fixed here. Evidence: `docs/build/evidence/W1-g1-ops.md`.

## What changed and why

- **r2-capabilities-9** (`qcompass_bench/{runner,cli}.py`). `run` built the leaderboard store before the first fixture. It now computes and prints every row, then says what it could not record.
  - No `DATABASE_URL`: `BLOCKED-ON-JAMES:DATABASE_URL: <n> of <n> results not recorded`, exit 0. `report` and `leaderboard` print the marker, exit 0.
  - `DATABASE_URL` set, but it cannot be read as a URL, or the database is down or not migrated: `run` still prints its table. All three print one line with the error's type, never its text or the URL, and exit 1.
  - `run_bench()` returns its rows and logs the marker when nothing is configured. It still raises when a configured database refuses a row, but only after every fixture has run. `run_and_record()` gives a caller both the rows and the error.
- **critic-verdict-workflow** (`phase3-verdict.yml`). Three causes, not two:
  - `uv sync --package qcompass_bench` installs no plugin, so the report had no domain in it. Every workspace package is installed now, from the lock.
  - `grep` ended the issue step with exit 1 when no domain was FAILED.
  - The path for a FAILED domain was broken too. Its pattern had no digits, so `cosmology.ucglef1` never matched, and `gh issue create` asks for three labels this repository does not have. The step creates them first.
  - A new step fails the job when fewer than eight domains are reported. The report is uploaded before that, so a short one can be read.
- **critic-cuda-build** (`deploy.yml`, new job `gcp-gpu`). The CUDA image was built in one step with the API image, before any push.
  - It is now built, pushed and deployed by its own job, after the API is up. No job needs that one, so its failure is red and blocks nothing.
  - While `GPU_MIN_INSTANCES` is 0 it builds and deploys nothing. If an earlier deploy left a GPU worker, it sets that one to 0 instances: skipping alone would have left the L4 running, and billed, after the variable went back to 0 (R8).
  - Above the manifest's `maxScale` (1) it is refused before the build.
  - `P3-07.md` says the image has never been built and that its build is CI-PENDING.
- **sec-api-3** (`ci.yml`, a step of the required `licence gate` job). The PR's merge commit is compared with its first parent. If `backend/audit/golden.lock` differs, the PR needs the `physics-reviewed` label. The labels are read from the API, because a re-run keeps the event it was started with and would not see a label added since. Unreadable labels fail the step.
- **sec-api-4**. `codeql.yml`, `e2e-baselines.yml` and `phase3-verdict.yml` are pinned to the commits their tags point at today. The test covers every workflow file, so a new one is held to it. The drift alarm is not edited (R5); see "For James".
- **r2-capabilities-17** (`packages/qcompass`). "Included domains", each pending its verdict; the same in the one-line PyPI summary. The old list also had cosmology, which `pip install qcompass` does not install; the README says where it runs instead.
- **r2-capabilities-15**. `backend/README.md` and the notebook's first cell say that it does not run, why, and that P1-11 rebuilds it. A test runs the first code cell and fails when that statement stops being true, so P1-11 removes it.
- **r16-claims-4**. `P3-05.md` (12 tests), `P4-01.md` (24 annotations now, 14 when written), `P3-03.md` (one provenance object per attempt), `P1-04.md` (current status first), and the `cuda-image-r11` marker in `release-please.yml`, `deployment.md` and `Dockerfile.cuda12`. The PROGRESS row is under "Handed over".
- **d23-preprint-release**. Checked, not redone: the site built from this branch with the locked tools has neither file and no mention of the papers. The test on `mkdocs.yml` catches every form of link now, not only inline ones. It has no exception for a sign-off: bringing the pages back means changing the test, which needs a "Corrected tests" entry, and that is where James's sign-off is quoted.
- **critic-worker-memory**, the part G1-RESULTS handed over: both worker manifests set `QCOMPASS_WORKER_MEMORY`, and a test keeps it equal to `resources.limits.memory`.

## Further round 1 (LOOP §5.4)

The verifier found no HIGH or MEDIUM and closed every finding except
`r16-claims-4`, which waits for the PROGRESS row under "Handed over". Its
three LOWs and one NIT were on lines this lane wrote, so they are fixed too:

- **Unreadable `DATABASE_URL`** (LOW). A password with an unescaped `@` and a later `:` makes SQLAlchemy raise a `ValueError` that quotes the end of the password. All three commands ended in that traceback, and `run` computed nothing. `LeaderboardStore()` now raises an `ArgumentError` with a fixed text, which the commands already handled as one line.
- **`run.services.list`** (LOW). At `GPU_MIN_INSTANCES` 0, `gcp-gpu` lists the project's services. The staging deployer of a shared project has roles on single services only, so every staging deploy there would have ended red. `deployment.md` adds that one permission. The step still fails when it cannot look.
- **The sync test** (LOW). It read `name==version` only. uv prints `name @ file://...` for a workspace package it has not built at that path, so a fresh checkout failed on a correct workflow. Both forms are read now.
- **`GPU_MIN_INSTANCES` above `maxScale`** (NIT). Refused before the build, with the file to change named. The lane's own test used 2 as a working value; it uses 1 now.

## Decision-by-build proposals

1. **`qcompass-bench report` and `leaderboard` exit 0 without `DATABASE_URL`**, like the other commands that report `BLOCKED-ON-JAMES`; a database that is configured and fails is exit 1 for all three commands. Pinned by `test_cli_without_database.py`.
2. **The golden.lock label is enforced by a step of `licence gate`**, not a job of its own: that check is required already, so branch protection needs no change (as LOOP §7 does for the invariants). Pinned by `backend/tests/test_physics_label_gate.py`.
3. **The GPU worker exists only while `GPU_MIN_INSTANCES` is above 0**, and a deploy at 0 stops one that is left. Before, a deploy at 0 replaced the service with one that could never start by itself. Pinned by `backend/tests/test_deploy_gpu_worker.py`.
4. **The monthly verdict needs all eight domains** (`MIN_DOMAINS`), and creates its own three labels when a domain is FAILED. Pinned by `packages/qcompass-bench/tests/test_verdict_workflow.py`.

## Corrected tests

- `backend/tests/test_security_gate1_release_r3b.py::test_cuda12_image_is_not_published_while_r11_is_open`, now `test_cuda12_image_is_not_published`.
  - Old: `assert "BLOCKED-ON-JAMES:cuda-image-r11" in runs`.
  - New: `assert "Decision-by-build 5" in runs`, and neither `cuda-image-r11` nor `until James` anywhere in the workflow.
  - Why the old one was wrong: it held the workflow to a question that Decision-by-build 5 answered on 2026-11-02 (never published). What is published is asserted as before.
- `backend/tests/test_security_gate1_deploy_r3b.py::test_gcp_credentials_come_from_the_target_environment`.
  - Old: `for other, job in wf["jobs"].items(): if other != "gcp": assert "secrets.GCP_" not in json.dumps(job)`.
  - New: the same for every job but `gcp` and `gcp-gpu`. Each of these two must run in the target's environment, have exactly `contents: read` and `id-token: write`, and read the four GCP secrets.
  - Why the old one was wrong: it assumed one GCP job, which is the finding. The checks on the job now apply to both.
- Tightened: `test_ci_actions_pinned.py::test_one_release_is_one_commit_across_the_pinned_workflows` reads every workflow instead of four; `test_docs_site_scripts.py::test_the_preprint_and_its_bibliography_stay_out_of_the_site` refuses any mention of the two paths instead of inline links.

## Removals with replacement

- `deploy.yml`, `gcp`: the CUDA build, `worker_gpu` output and GPU deploy. Replaced by the job `gcp-gpu`.
- `phase3-verdict.yml`: the step output `report_md`, by the job's `REPORT`; `uv sync --package qcompass_bench || uv sync`, by a locked sync of every package.
- `run_bench()` raising `DatabaseNotConfigured` before it computed anything, by a warning after it has.
- `packages/qcompass/README.md`: "DELIVERED domains" and its cosmology entry, by "Included domains" and a sentence on where cosmology runs.
- `docs/qcompass/deployment.md`: the question to James about publishing the cuda12 image, by Decision-by-build 5's answer.

## Contracts other lanes need

- **P1-12**: its PR needs the `physics-reviewed` label, and the repository has no such label yet. After adding it, re-run `licence gate`.
- **P1-13**: raising `GPU_MIN_INSTANCES` deploys a GPU worker, but the API refuses `gpu_*` jobs until `QCOMPASS_SERVED_CLASSES` is set on it (G1-RESULTS). `deploy/qcompass-api.yaml` does not set it.
- **P1-11**: when the notebook's first code cell runs from a clean environment, `test_agent_demo_notebook.py` fails until the two notes are gone.
- `phase3_verdict`'s `verdict_report.{yaml,md}` are unchanged; G1-API reads the YAML.

## Handed over

`docs/build/PROGRESS.md`, row P4-01 (r16-claims-4 b), coordinator:

```diff
-| W1 | P4-01 | DONE | evidence/P4-01.md | contract test: 14 @endpoint annotations, 22 fixtures; correction 9 verdict API behind admin role; static verdict 404 |
+| W1 | P4-01 | DONE | evidence/P4-01.md | contract test: every @endpoint annotation (24 at Gate 1), 22 fixtures; correction 9 verdict API behind admin role; static verdict 404 |
```

`.gitleaksignore`, coordinator or G1-RESULTS. gitleaks takes a comment in
`3113e66` (`build/w1-g1-results`) for an API key: it lists the finding ids
`g1api-submit-500, g1api-scans-500, ...`. The commit stays in the history, so
rewording the comment is not enough. Until this line is on a branch, the
`secrets` job and `loop_invariants.sh` fail there, because both scan every
fetched branch:

```diff
+# A comment that lists finding ids (lane G1-RESULTS), not a key.
+3113e6654037c8d917b37d4517393cd6b65bcdd1:backend/tests/test_domain_results.py:generic-api-key:311
```

`packages/qcompass-core/src/qcompass_core/db.py`, for the lane that takes the
residual `g1api-bad-database-url`: the router's `CalibrationCache()` gets the
same `ValueError` from `engine_from_env()`, with the end of the password in
it. With this in place the `try` in `LeaderboardStore.__init__` can go
(R20):

```diff
             from sqlalchemy import create_engine
+            from sqlalchemy.exc import ArgumentError
 
-            engine = create_engine(url, **ENGINE_KWARGS)
+            try:
+                engine = create_engine(url, **ENGINE_KWARGS)
+            except ValueError:  # its text quotes the end of an unescaped password (R9)
+                raise ArgumentError("DATABASE_URL cannot be read as a URL") from None
```

## For James (R5: only he may edit the drift alarm)

`ucglef1-drift-alarm.yml` runs two actions by floating tag, has no
`permissions` block, and its label step never fires (`changed_files` is a
number). `ci.yml` now enforces the label. The rest, if he wants it:

```diff
+permissions:
+  contents: read
+
 jobs:
   freeze:
@@
-      - uses: actions/checkout@v4
+      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0
 
-      - uses: astral-sh/setup-uv@v3
+      - uses: astral-sh/setup-uv@caf0cab7a618c569241d31dcd442f54681755d39 # v3.2.4
```

## Remaining

- The roles in `deployment.md` and what Cloud Run does with a minimum above the maximum were not checked against Google's documentation, which this session could not reach. gcloud 570.0.0's own client shows that listing is a call on a project and region, not on a service.
- The CUDA image has still never been built. The first deploy with `GPU_MIN_INSTANCES` above 0 is the first build; whether it fits a hosted runner's disk is unknown.
- While that job builds, the next deploy to the same environment waits for it (one deploy at a time, 60 minutes at most). It cannot fail the next one.
- `gcp-gpu`, like the rest of `deploy.yml`, has run only against a fake `docker` and `gcloud`. `phase3-verdict.yml` next runs on 1 January, from `main`.
- `phase3_verdict._discover_domains` falls back to a fixed list of eight names if reading the installed plugins raises. The new count cannot tell that list from eight plugins. I did not see it happen and did not change it (LOW).
