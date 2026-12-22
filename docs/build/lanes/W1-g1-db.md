# W1 Gate 1 lane G1-DB (`build/w1-g1-db`)

Base `307d4b1`. Findings: `db-grants` (HIGH), `critic-supabase-shim` (MEDIUM),
`authdb-null-role`, `authdb-conscript`, `ops-seed-unconfirmed` (LOW). All five
were reproduced and are fixed. Evidence: `docs/build/evidence/W1-g1-db.md`.

## What changed and why

- **authdb-null-role**: `20261221100000_qcompass_service_role_guards`.
  - `null not in ('service_role')` is null, and plpgsql takes null for false, so a session without a role claim ran `claim_next_job`, `reap_expired_jobs`, `heartbeat_job` and `complete_job`. They now use `is distinct from`.
  - `claim_next_job` was executable by PUBLIC, so revoking it from `anon` and `authenticated` alone would have changed nothing. It is revoked from all three.
  - A test refuses this comparison in every function in `public`.
- **critic-supabase-shim, the claim**: `20261221100100_qcompass_email_confirmed_source`.
  - Supabase access tokens have no top-level `email_verified`, so on a real project `claim_admin` always answered false. The `tool_call_audit` insert policy and the `tenants` insert policy read the same claim and refused everyone too.
  - All three now read `auth.users.email_confirmed_at` through `qcompass_email_confirmed()`, which answers only for the caller. `claim_admin` also compares the address with `auth.users`, and no longer accepts a null `_email`.
- **authdb-conscript**: `20261221100200_qcompass_tenant_invitations`.
  - An owner or admin inserts `(tenant_id, user_id, role)` into `public.tenant_invitations`. Only the invited user turns it into a membership, with `accept_tenant_invitation(<invitation id>)`. Either side can delete it. It is not honoured once its sender is no longer owner or admin.
  - Clients can no longer insert into `tenant_members`. Role changes and removals work as before. A trigger keeps a membership's tenant and user fixed for every writer, so one user's row cannot be turned into another's.
- **db-grants**: `20261221100300_qcompass_explicit_grants`.
  - Every table, sequence and function in `public`, main's seven migrations included, first loses every privilege of PUBLIC, `anon`, `authenticated` and `service_role`, then gets what it needs. The result is the same on a new project, an old one and one with no defaults.
  - Clients get a command on a table only where a policy lets them use it; a test compares the two. `service_role` gets what the SQL of the API, worker, package stores and seed uses; a test runs that SQL as `service_role`.
  - Narrower than the table: `anon` on `profiles` (never `id`, as before), `authenticated` on `api_keys` (never `key_hash`), on `tenant_members` (update of `role` only) and on `tenant_invitations` (insert of three columns).
  - `prune_old_audit_rows` and `ensure_personal_tenant` were callable by anyone on an older project. They are the owner's only.
- **critic-supabase-shim, the shim**: `supabase_shim.sql` now has a new project's default privileges, and the whole suite runs on it. `backend/tests/test_db_privileges.py` walks every table, column, sequence and function and asserts the exact matrix, so a migration that forgets a grant or gives one too many fails.
- **ops-seed-unconfirmed**: `ucgle_f1/db/seed_admin.py`.
  - The seed marks the account it creates (`app_metadata.qcompass_admin_seed`, which only a service key can write). An account that was already there gets the role only with that mark and a confirmed email. One that already is an admin is left as it is. Any other fails the job, unchanged, with a message that says what to do and names no address.
  - "Confirmed" is `email_confirmed_at` only. `confirmed_at`, which the seed also accepted, is set by a confirmed phone too.

## What could and could not be confirmed about Supabase (2026-12-21)

`supabase.com` is blocked here. Its documentation source and the auth server's code were read on `raw.githubusercontent.com` (`master`).

- Confirmed: what older projects grant and what "Automatically expose new tables" off leaves behind: TRUNCATE, REFERENCES, TRIGGER (and MAINTAIN on Postgres 17) on tables, UPDATE on sequences, EXECUTE on functions through PUBLIC (`guides/api/securing-your-api.mdx`, "Default privileges"). The shim models exactly this.
- Confirmed: the token's claims (`guides/auth/jwt-fields.mdx`; `supabase/auth` `internal/tokens/service.go`, `AccessTokenClaims`), and that `postgres` may read `auth.users` (`supabase/postgres` `nix/tests/expected/auth.out`).
- From search results only: the dates, new projects from 2026-05-30 and all projects from 2026-10-30 (changelog 45329).
- Not confirmed: the defaults of `qcompass-staging` itself. The migration does not depend on them.

## Decision-by-build proposals

1. **Explicit grants, no `ALTER DEFAULT PRIVILEGES`.** It would bind objects nobody has written and leave today's as they are, and would change a setting that belongs to the project. Pinned by the matrix on three kinds of project.
2. **A migration that adds an object to `public` grants it in the same file and adds its row to `test_db_privileges.py`.** Pinned by the same test.
3. **`key_hash` is not readable through the Data API**, although tenant admins may read the rest of their keys' rows. No client reads it.
4. **The seed refuses an account it did not create; it does not take it over.** A new password revokes sessions and pending links (`User.UpdatePassword`) but leaves linked identities, a phone number and MFA factors that whoever registered the account may have added. Deleting it would delete what belongs to it, which is a person's decision. Cost: someone who registers the address before the first seed stops the deploy until James deletes that user. Pinned by `test_seed_refuses_an_account_it_did_not_create`.
5. **Consent is per invitation.** Accepting takes the invitation's id, so an invitation withdrawn and re-issued with another role is not accepted by an earlier click. It ends with its sender's role. Pinned in `test_security_gate1_g1db.py`.

## Corrected tests

Each old assertion encoded the defect or the shape of a token Supabase does not issue. Coverage is kept or raised.

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_staging_db.py::test_seed_reuses_a_user_who_signed_up_and_leaves_it_unchanged` | an unconfirmed account that signed up: exit 0, `has_role(..., 'admin')` is true | replaced by `test_seed_refuses_an_account_it_did_not_create` (8 cases): exit 1, no role, account unchanged, and the seed works once the account is deleted | it asserted `ops-seed-unconfirmed` as correct |
| `test_staging_db.py::test_seed_handles_email_exists_from_the_create` | the same through 422 `email_exists`: role granted | the `create` cases of the same test, plus `test_seed_leaves_an_account_that_already_is_admin_unchanged[create]` for the path that still succeeds | same |
| `test_staging_db.py::test_seed_creates_the_admin_once_…` | create body `{"email", "email_confirm"}` | also `"app_metadata": {"qcompass_admin_seed": true}` | the mark is new |
| `test_staging_db.py::test_seed_never_deletes_a_user_it_did_not_create` | the existing account is unconfirmed | an earlier run's account, confirmed and marked | the unconfirmed one is now refused earlier; the assertions are unchanged |
| `test_security_gate1.py::test_sf4_agent_memory_is_tenant_scoped` | `count(*)` of `agent_approval_tokens` as a member `== 0` | `raises(InsufficientPrivilege)` | service-only table: refused, not empty (stricter) |
| `packages/qcompass-router/tests/test_postgres_stores.py::test_rls_free_tier_rows_…` | a client's update of the ledger: `rowcount == 0` | `raises(InsufficientPrivilege)` | same (stricter) |
| `_as`/`_user` helpers in `test_security_gate1.py`, `…_round2.py`, `…_round3b.py`, `…_round5_ops.py`, `test_staging_db.py` | claims carry `"email_verified": True`; users unconfirmed | no such claim; users have `email_confirmed_at` | no Supabase token has that claim, which is why the suite never saw the defect |
| the same files' tests that roll back to main's schema and act as a client | relied on the shim's blanket default grants | call `grant_as_older_projects_did()` after the rollback | main's schema ran on an older project; now said, not assumed |
| `test_worker_queue_migration_is_reversible_without_data_loss`, `test_sf1_sf2_queue_migration_is_reversible`, `test_c3_attempt_lease_migration_is_reversible` | roll back from `20261102105000` down; the same versions are applied again | roll back `20261221100000` first; it is applied again last | it replaces two of the bodies those tests roll back |
| `test_postgres_stores.py`, four single-version rollbacks | re-apply that version only | then `restate_grants()` | a re-created table has only the project's defaults |

## Removals with replacement

- The shim's `grant all` default privileges: replaced by the migrations' own grants, which the suite now tests.
- Policy `admins manage members`: replaced by `admins change member roles`, `admins remove members` and the invitation. The down migration restores it.

## Contracts for other lanes

- **Any lane adding a migration**: see Decision 2 above.
- **P4-06 (accounts page)**: list pending invitations with `select id, tenant_id, role, invited_by from tenant_invitations`; accept with `rpc('accept_tenant_invitation', { _invitation: id })`, which returns false when there is nothing to accept; decline or withdraw with `delete`. The invited user cannot read the tenant's name before accepting: the API can supply it. A route that adds a member on a user's request must create an invitation; `AuthStore.add_member` is the service's own path and asks nobody.
- `src/integrations/supabase/types.ts` needs the new table and function when P4-06 uses them.

## Remaining

- Nothing here ran against a real Supabase project. On the first staging deploy, check that `staging-db` seeds the admin and that `select * from public.runs` through PostgREST answers for a signed-in user.
- The shim's MAINTAIN branch needs Postgres 17; CI and this machine have 16.
- Rolling back one older migration under newer ones re-creates its tables and functions without the later grants and guards. Roll back from the newest down.
- Pre-existing, not touched: a client that creates a second tenant (`verified users create tenants`) is not made its owner, so it cannot see it. There is no `create_tenant` function in the repository; the paths that work are `ensure_personal_tenant` (signup) and `AuthStore.ensure_tenant`. P4-06.
- Pre-existing, not touched: `is_tenant_member` and `tenant_role` answer for any pair of ids to whoever may execute them. The policies need them; both ids are random UUIDs.
