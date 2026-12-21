# Evidence: W1 Gate 1 lane G1-DB (`build/w1-g1-db`)

Base `307d4b1`, 2026-12-21. Lane notes: `docs/build/lanes/W1-g1-db.md`.

Versions: Python 3.13.18 (CI uses 3.12), PostgreSQL 16.15, pytest 9.2.0,
psycopg 3.3.6, SQLAlchemy 2.1.6, httpx 0.28.1, FastAPI 0.162.0, sqlmodel
0.0.48, ruff 0.17.3.

**Before** is `git archive 307d4b1` in its own directory with this branch's
test files and `pytest_plugin.py` copied in; **after** is this branch. In the
"before" tree `seed_admin.py` also gets the constant `SEED_MARK`, a name the
new tests use, and nothing else. Commands run in `backend/`.

## db-grants

The base suite on a database with a new project's defaults (only
`supabase_shim.sql` replaced by this branch's):

```
$ pytest -q tests/test_staging_db.py tests/test_postgres_stores.py tests/test_security_gate1_round2.py \
    tests/test_security_gate1_round3b.py tests/test_security_gate1_round5_ops.py tests/test_security_gate1.py \
    tests/test_worker_queue.py
45 failed, 182 passed   exit 1
test_empty_database_migrate_then_seed: admin seed failed: InsufficientPrivilege: permission denied for table user_roles
```

| Command | Before | After |
|---|---|---|
| `pytest -q tests/test_db_privileges.py` | exit 1: 11 failed, 1 passed | exit 0: 12 passed |

Before, for the finding's reason: `tables runs: expected ('r', 'rawd', 'raw'),
is ('Dxt', 'Dxt', 'Dxt')` and 63 more on a new project, 65 on an old one
(`rawdDxt` for all three roles on most tables), 50 with no defaults; as a signed-in user
`permission denied for table user_roles`, as `anon` `permission denied for
table runs`, as `service_role` `permission denied for table tenants`.

## critic-supabase-shim

- The shim now has a new project's defaults, and the suites below run on it.
- The matrix is seen to fail: `test_the_matrix_catches_a_forgotten_grant_and_one_too_many` adds a table and a function without grants, one table grant, one column grant and one EXECUTE too many, and takes one away. Each is reported.
- The claim, `pytest -q tests/test_security_gate1_g1db.py -k "claims_admin or audit_rows or confirmation or email_source"`: before exit 1, `test_the_first_confirmed_user_claims_admin_with_a_real_token` fails with `assert False is True` (a confirmed user with a real token's claims was refused), `test_an_unconfirmed_user_never_claims_admin_…` with `assert True is False` (an `email_verified` claim was believed). After: exit 0.

## authdb-null-role and authdb-conscript

Base with its own shim, as the reviewers ran it:

| Command | Before | After |
|---|---|---|
| `pytest -q tests/test_security_gate1_g1db.py` | exit 1: 22 failed, 6 passed | exit 0: 28 passed |

- `test_a_job_function_refuses_a_session_without_a_role_claim[claim_next_job, reap_expired_jobs, heartbeat_job, complete_job]`: `DID NOT RAISE RaiseException`. `test_clients_cannot_execute_…[claim_next_job-anon, -authenticated]`: `DID NOT RAISE InsufficientPrivilege`.
- `test_an_owner_cannot_make_anyone_a_member`: `DID NOT RAISE InsufficientPrivilege` (the insert succeeded).
- The six tests that pass before are the controls: three functions were already revoked from the clients, for two roles.

## ops-seed-unconfirmed

| Command | Before | After |
|---|---|---|
| `pytest -q tests/test_staging_db.py` | exit 1: 10 failed, 111 passed | exit 0: 121 passed |

`test_seed_refuses_an_account_it_did_not_create` (8 cases): before
`(0, 'admin user … admin role: granted …') == (1, '')`, the role was granted.
The other two: the created account carries no mark, and `confirmed_at` counted
as a confirmed email (`supabase/auth` `20210722035447_adds_confirmed_at`: it is
`LEAST(email_confirmed_at, phone_confirmed_at)`).

After, the job log for an account the seed did not create:

```
admin seed failed: an Auth user with the admin email already exists and its email address is not confirmed, so
whoever registered it could hold the admin role; nothing was granted or changed. Delete that user in the Supabase
dashboard (Authentication > Users) and run this job again: it creates the admin itself
```

## Migrations

Up, down and up again, on a new and on an older project:
`test_the_down_migration_restores_what_the_project_granted[new, old]` (every
privilege as before), `test_the_guard_migration_is_reversible`,
`test_the_email_source_migration_is_reversible`,
`test_the_invitation_migration_is_reversible_without_data_loss`,
`test_the_migrations_are_idempotent`.

## Full suites

Run in parts side by side with other lanes; `-m "not slow"` as in CI.

| Suite | Result |
|---|---|
| Backend part A: DB, security and deploy files (475 tests) | 474 passed, 1 failed: `test_c3_attempt_lease_migration_is_reversible` rolled `20261102105000` back under the newer `20261221100000`. Corrected (lane notes) |
| Part A again after that correction: `test_postgres_stores`, `test_security_gate1`, `…_g1db`, `…_worker`, `test_db_privileges` | exit 0: 132 passed |
| Backend part B: everything else (`tests` and `audit`) | exit 0: 794 passed, 1 xfailed (V2 η_B, pre-existing) |
| `pytest packages/qcompass-router packages/qcompass-bench packages/qcompass-core --import-mode=importlib` | exit 0: 222 passed, 1 skipped |
| `ruff check packages` | exit 0 |

`test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout` failed
once in an earlier part-A run at a load average of 9 on 4 CPUs (the handler
process had not started within its timeout) and passed alone and in the two
later runs. This lane does not touch it.
