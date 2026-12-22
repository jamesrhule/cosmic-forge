# Evidence: W2-BASE-DB, the database residuals of Gate 1 (`build/w2-base`)

Base `3accb5a`, 2026-12-22. Lane notes: `docs/build/lanes/W2-base.md`.

Versions: Python 3.12.13, PostgreSQL 16.15, pytest 9.2.0, psycopg 3.3.6,
SQLAlchemy 2.1.6, httpx 0.28.1, FastAPI 0.162.0; Node 22.23.5, vitest 4.1.12,
React 19.2.5, @supabase/supabase-js 2.104.1, TypeScript 5.9.3. No lock file
changed.

**Before** is `git archive 3accb5a` in its own directory with this branch's
five test files copied in, on a fresh cluster. **After** is this branch. Each
file ran by itself in `backend/` with
`TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:530x/postgres`, a throwaway
cluster. Nothing here talked to staging, production or any Supabase project.

## Done-when

Every residual has a test that fails before its fix and passes after (wording
only excepted), and the files that hold them pass. In `backend/`:

```
$ uv run --frozen --no-sync pytest -q tests/test_db_w2_residuals.py tests/test_db_privileges.py \
    tests/test_staging_db.py tests/test_security_gate1_g1db.py tests/test_security_gate1_round5_ops.py
205 passed in 109.67s (0:01:49)
exit 0
```

| `pytest -q tests/<file>` | Before | After |
|---|---|---|
| `test_db_w2_residuals.py` (new) | exit 1: 21 failed, 1 passed | exit 0: 22 passed |
| `test_db_privileges.py` | exit 1: 7 failed, 5 passed | exit 0: 12 passed |
| `test_staging_db.py` | exit 1: 8 failed, 122 passed | exit 0: 130 passed |
| `test_security_gate1_g1db.py` | exit 1: 3 failed, 25 passed | exit 0: 28 passed |
| `test_security_gate1_round5_ops.py` | exit 1: 1 failed, 12 passed | exit 0: 13 passed |

The one test that passes before in the new file is a control
(`test_deleting_an_account_or_a_tenant_still_works`).

## Each residual

**db1-claim-admin.** Before,
`test_a_confirmed_user_nobody_named_does_not_become_the_first_admin` fails with
`assert True is False`: with no admin and an unconfirmed account on the admin's
address, `mallory@example.test` called `claim_admin` and got the role. After:
false, no admin. The person the operator named still claims it
(`test_the_person_the_operator_named_claims_admin_from_the_page`), and on the
page: `vitest run src/lib/__tests__/claimAdmin.test.tsx`, exit 0, 2 passed; the
same file also passes against the frontend lane's working tree of 07:43 UTC,
which is changing `login.tsx` and `auth.tsx`.

**db1-invite-rejoin.** Before,
`test_a_removed_member_does_not_come_back_through_an_old_invitation` fails with
`assert True is False`: invited as admin, added as member by the service,
removed, and `accept_tenant_invitation` let them back in. Two more fail the
same way (invited while a member; an admin who removed himself). Joining left
the invitation standing (`[(1,)] == [(0,)]`), and a member could be invited
(`DID NOT RAISE InsufficientPrivilege`).

**db1-rls-matrix.** The check of `3accb5a` and this branch's, given the same
database with one fault each:

```
alter table public.jobs disable row level security
  old: []
  new: ['row-level security jobs: expected on, is off']
grant select on public.runs to anon with grant option
  old: []
  new: ["grant options runs: expected not in the matrix, is {'anon'}"]
```

Both faults are now in
`test_the_matrix_catches_a_forgotten_grant_and_one_too_many`. (On the base the
whole file fails, because the matrix names this branch's new objects.)

**ops5-backfill-reapply.** Before, with the events of an API run deleted,
running `20261130100000` again gives
`{'qc_genuine': ('client', 'cancelled')}` instead of `('api', 'queued')`, and so
does a down and an up. After, both leave it alone, and a planted run beside it
is still reset and its job cancelled, on the first re-application and on the
second.

**ops5-seed-warnings.** Before, a seed that failed at Auth, at the account
check, at the role row or on the database printed nothing about the report
(`[] == ['forged-row report: 1 row(s) …']`, with and without Actions). After:
the warning line, the annotation under Actions, then the failure.

**ops5-role-test.** The branch was right, so the test passes on the base too;
what was missing is the test.
With the branch taken out (`set local role service_role` always), the new test
is the only one of the file that fails:
`permission denied to set role "service_role"`, 1 failed, 129 passed.

**ops5-forged-wording.** Wording only. That the caveat is true was probed: a
member of two tenants made a run and a job in the first under main's policies,
the guards were applied, the member moved their own run to the second, and
`qcompass_forged_row_gate()` went from no row to
`('job_tenant_differs_from_run', True)`.

## The new tests catch the fixes being undone

`test_db_w2_residuals.py` with one change to the migrations at a time:

| Change | Result |
|---|---|
| the trigger function without `security definer` | 1 failed: the service adds a member |
| the trigger on delete only | 2 failed |
| the trigger on insert only | 2 failed |
| a claim that does not use the name up | 2 failed |
| the re-applied origin fix ignores the jobs handed over | 1 failed |

## Migrations

Up, down and up again: `test_the_named_admin_migration_is_reversible_and_keeps_names`
(a table with names is renamed and comes back, an empty one goes),
`test_the_invitation_clean_up_is_reversible`,
`test_rolling_the_origin_fix_back_and_forth_…`, and
`test_the_down_migration_restores_what_the_project_granted[new, old]`, which
rolls every migration from `20261221100300` on back and compares every
privilege. Re-running each file from 2026-12-21 on changes nothing
(`test_the_migrations_are_idempotent`).

## Suites

| Command | Result |
|---|---|
| `pytest -q -m "not slow"` in `backend/`, everything (1980 tests), in two parts | first run: 1822 passed and the 1 known xfail, no failure, then ended by a SIGTERM from outside at test 1823 (exit 143; the machine is shared with other lanes). Second run, the 19 files from there to the end: exit 0, 162 passed, 1 deselected |
| `pytest -q -m "not slow"` over the 26 backend test files that use the database or roll back a migration | exit 0: 688 passed |
| `pytest packages/qcompass-router/tests/test_postgres_stores.py packages/qcompass-bench/tests packages/qcompass-core/tests -q --import-mode=importlib` | exit 0: 104 passed, 1 skipped |
| `vitest run` | exit 0: 48 files, 789 passed |
| `eslint`, `prettier --check` on the changed files, `tsc --noEmit` | exit 0 |
| `scripts/loop_invariants.sh plan freeze physics_hash r19 uv_lock` | exit 0: loop invariants hold |
| `scripts/test_ratchet.py` | exit 0: python 2418, typescript 1016; markers unchanged (127 skips, 1 xfail) |
| `gitleaks git . --redact --exit-code 1` | exit 0: no leaks found |
