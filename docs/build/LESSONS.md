# Lessons

Each defect class seen in this build and the check that now catches it (LOOP.md §4). A class seen twice gets a check; "pending" names the lane that owes it.

| Class | Seen | What catches it now |
|---|---|---|
| A check that cannot fail: it compares a thing with itself, reads the wrong field, or passes on broken input. | The first V4 cross-check (two evaluations of one ODE solution); the drift alarm's label step (`changed_files` is a count); `prettier --check` on `docs/build/`, which is ignored; `bun install --frozen-lockfile --dry-run` on a stale lockfile. Also M3's unitarity check, which held while the coefficients it checks were wrong by 20 % to 99 %. | `test_m3_convergence.py` for M3. Rule for every new gate: show it failing on a broken input before trusting it. `test_loop_scripts.py` does so for the loop's own checks. |
| Predicting how sympy rounds or cancels a constant instead of measuring it. | Custom-potential floors in rounds R4-API, R5 and its follow-up. | Pending R5-CAPS round 3: constants are built step by step and measured; a seeded fuzz with cancelling Floats. |
| Tests that use fixture-shaped data while real worker output has another shape. | Seven domains' results and the gravity guard; the contract test checks fixtures only. | Pending G1-RESULTS: a worker-to-UI test per domain on real output. |
| Sample or synthetic data shown without its label (R7). | The sample verdict, the particle suite, four demo runs, an invented citation in `references.bib`. | Pending G1-FE: `syntheticFixtures.test.ts` over every fixture with result values. Pending Decision 23 lane: the bibliography check. |
| A lane's corrected tests or removals recorded only in its lane notes. | PHYS3, then P1-04, API3, DB3, FE3 and OPS2. | The test ratchet needs a new "Corrected tests" ledger entry that names the test. |
| Relying on a platform default that changes (table grants, a new project's settings). | Supabase's default privileges. | `supabase_shim.sql` has a new project's defaults and `test_db_privileges.py` checks the exact privilege matrix on three kinds of project. |
| New advisories turn CI red on an unrelated commit. | npm on 2026-11-02 and 2026-12-21. | The audit gate, by design. Fix by upgrading within range; nothing is allowlisted without a ledger entry. |
| A shallow clone gives wrong history (a scanner blames the boundary commit, "first commit" is the boundary). | gitleaks at `e6afe48`; the first draft of the plan check. | `loop_invariants.sh plan` refuses a shallow repository. |
| A "flaky" test that is really a wrong test: it asserts a passing state (a loading text) and the page's end state is broken. | The cosmology domain visualizer, recorded as a flake on 2026-11-30 and red in CI on 2026-12-21. | Rule: a flake is investigated to its cause before it is listed as a residual. Browser tests assert the end state. |
| A local browser run that tested another lane's server: both used the default ports, and Playwright reuses a server that already listens. | G1-FE and G1-RESULTS on 2026-12-22. | Each lane has its own port range and runs Playwright with `CI=1`. CI is the authority for browser results. |
