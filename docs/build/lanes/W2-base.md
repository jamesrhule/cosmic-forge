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
