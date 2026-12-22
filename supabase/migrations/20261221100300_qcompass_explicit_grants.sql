-- Gate 1 final review (lane G1-DB, db-grants): every table, sequence and
-- function in public states its own privileges. Additive and idempotent
-- (R13); the inverse is down/20261221100300_qcompass_explicit_grants.down.sql,
-- which puts back the privileges this migration found.
--
-- Main's migrations and ours enabled row-level security and relied on
-- Supabase to grant anon, authenticated and service_role everything on every
-- new object in public. Projects created since 2026-05-30 no longer do that
-- (supabase changelog 45329; "Securing your API" in the docs), and the
-- product database is one of them (LEDGER Decision 20). There every client
-- request and the admin seed failed with 42501, permission denied.
--
-- What a role gets:
--   * anon, authenticated: a command on a table only where a row-level
--     security policy lets that role use it. RLS still decides the rows.
--   * service_role: the commands the server's own SQL uses (API, worker,
--     package stores, admin seed). It bypasses RLS. DATABASE_URL connects as
--     the tables' owner, who needs no grant; the server also works when it
--     acts as service_role.
--   * Functions: the Data API's callers of claim_admin, check_rate_limit and
--     accept_tenant_invitation; the roles whose policies, checks or triggers
--     call a helper; service_role for the job functions and the report.
--     Trigger functions need no EXECUTE to fire.
-- Everything else is revoked first, for every one of these objects, so the
-- result is the same whatever the project granted by default: also what a new
-- project still hands out (TRUNCATE, REFERENCES, TRIGGER and MAINTAIN on
-- tables, UPDATE on sequences, EXECUTE on functions to PUBLIC) and what an
-- older one did (everything; prune_old_audit_rows was callable by anyone).
--
-- No ALTER DEFAULT PRIVILEGES: it would bind objects nobody has written yet
-- and leave these ones as they are. A migration that adds an object grants
-- it in the same file; backend/tests/test_db_privileges.py compares every
-- object in public with the expected matrix and fails when one is missing.

-- 1. What was granted before, one row per grant, for the down migration.
--    Written once, when the table is created. No product data.
do $$
begin
  if to_regclass('public._qcompass_grants_before_20261221100300') is null then
    create table public._qcompass_grants_before_20261221100300 (
      kind       text not null check (kind in ('table', 'sequence', 'function')),
      object     text not null,
      columns    text not null default '',
      grantee    text not null,
      privilege  text not null,
      primary key (kind, object, columns, grantee, privilege)
    );
    insert into public._qcompass_grants_before_20261221100300 (kind, object, columns, grantee, privilege)
    select o.kind, o.object, o.columns, coalesce(r.rolname, 'public'), a.privilege_type
      from (
        select case c.relkind when 'S' then 'sequence' else 'table' end as kind,
               format('public.%I', c.relname) as object, '' as columns, c.relacl as acl
          from pg_class c
         where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p', 'v', 'm', 'f', 'S')
           and c.oid <> 'public._qcompass_grants_before_20261221100300'::regclass
        union all
        select 'table', format('public.%I', c.relname), format('(%I)', t.attname), t.attacl
          from pg_attribute t join pg_class c on c.oid = t.attrelid
         where c.relnamespace = 'public'::regnamespace and t.attacl is not null
        union all
        select 'function', format('public.%I(%s)', p.proname, pg_get_function_identity_arguments(p.oid)),
               '', coalesce(p.proacl, acldefault('f', p.proowner))
          from pg_proc p where p.pronamespace = 'public'::regnamespace
      ) o
      cross join lateral aclexplode(o.acl) a
      left join pg_roles r on r.oid = a.grantee
     where a.grantee = 0 or r.rolname in ('anon', 'authenticated', 'service_role');
  end if;
end $$;
alter table public._qcompass_grants_before_20261221100300 enable row level security;

-- 2. Nothing by default.
revoke all on table
  public.user_roles, public.profiles, public.tenants, public.tenant_members, public.tenant_invitations,
  public.runs, public.run_results, public.audit_reports, public.viz_timelines, public.run_provenance,
  public.jobs, public.job_events, public.scans, public.api_keys, public.tenant_budgets,
  public.tool_call_audit, public.api_rate_limit, public.system_incidents,
  public.agent_hypotheses, public.agent_plans, public.agent_approval_tokens,
  public.agent_run_links, public.agent_tool_calls, public.agent_patches,
  public.router_calibration_daily, public.router_calibration_devices, public.router_pricing_cache,
  public.router_free_tier_ledger, public.bench_runs,
  public._qcompass_origin_reset_20261130100000, public._qcompass_job_cancel_20261130100000,
  public._qcompass_forged_row_baseline_20261130102000, public._qcompass_grants_before_20261221100300
from public, anon, authenticated, service_role;

revoke all on function
  public.has_role(uuid, public.app_role), public.is_tenant_member(uuid, uuid), public.tenant_role(uuid, uuid),
  public.qcompass_can_write_run(uuid, uuid), public.qcompass_email_confirmed(),
  public.qcompass_privileged_writer(regclass), public.qcompass_text_is_uuid(text),
  public.qcompass_user_owned_dev(uuid),
  public.claim_admin(text), public.check_rate_limit(text, double precision, double precision),
  public.accept_tenant_invitation(uuid), public.ensure_personal_tenant(uuid), public.prune_old_audit_rows(),
  public.claim_next_job(text, public.compute_class[], int), public.reap_expired_jobs(),
  public.heartbeat_job(uuid, text, int), public.heartbeat_job(uuid, text, int, int),
  public.complete_job(uuid, jsonb, text), public.complete_job(uuid, text, jsonb, text),
  public.complete_job(uuid, text, int, jsonb, text),
  public.qcompass_forged_row_report(), public.qcompass_forged_row_gate(),
  public.handle_new_user(), public.handle_new_user_profile(), public.handle_new_user_tenant(),
  public.touch_updated_at(), public.runs_status_transition_guard(), public.qcompass_tenants_guard(),
  public.qcompass_runs_origin_guard(), public.qcompass_agent_memory_dev_guard(),
  public.qcompass_membership_identity_guard()
from public, anon, authenticated, service_role;

-- 3. Clients (PostgREST), signed in or not. Catalog, bylines, /status.
grant select on table
  public.runs, public.run_results, public.audit_reports, public.viz_timelines,
  public.bench_runs, public.system_incidents
to anon, authenticated;
-- anon never reads profiles.id (20260425015026); src/lib/profiles.ts reads
-- and filters by id for signed-in users.
grant select (display_name, handle, bio, avatar_url, affiliation, created_at) on table public.profiles to anon;

-- 4. Signed-in clients.
-- Their own runs and what hangs off them (src/lib/persistence.ts).
grant insert, update, delete on table
  public.runs, public.run_results, public.audit_reports, public.viz_timelines
to authenticated;
grant select, insert, update on table public.profiles to authenticated;
grant select, insert on table public.tool_call_audit to authenticated;
-- Tenancy. A membership starts with accept_tenant_invitation; only its role
-- can be changed (20261221100200).
grant select, insert, update on table public.tenants to authenticated;
grant select, delete on table public.tenant_members to authenticated;
grant update (role) on table public.tenant_members to authenticated;
grant select, delete on table public.tenant_invitations to authenticated;
grant insert (tenant_id, user_id, role) on table public.tenant_invitations to authenticated;
-- What the service writes and a tenant's members read. key_hash stays with
-- the service: nobody needs to read it.
grant select on table
  public.run_provenance, public.jobs, public.job_events, public.tenant_budgets,
  public.agent_hypotheses, public.agent_plans, public.agent_run_links,
  public.agent_tool_calls, public.agent_patches,
  public.router_calibration_daily, public.router_calibration_devices,
  public.router_pricing_cache, public.router_free_tier_ledger
to authenticated;
grant select (key_prefix, tenant_id, scopes, label, issued_at, expires_at, revoked_at, created_by)
  on table public.api_keys to authenticated;
grant select, insert on table public.scans to authenticated;
-- The policies let admins manage these; everyone else reads at most.
grant select, insert, update, delete on table public.user_roles to authenticated;
grant insert, update, delete on table public.system_incidents to authenticated;

-- 5. The server. AuthStore, JobQueue, plan limits, ScanRegistry,
--    ConversationStore; qcompass-router and qcompass-bench; the admin seed.
grant select, insert, update on table
  public.tenants, public.tenant_members, public.api_keys, public.tenant_budgets,
  public.runs, public.run_results, public.run_provenance, public.jobs,
  public.agent_approval_tokens, public.agent_run_links, public.agent_patches,
  public.router_calibration_daily, public.router_calibration_devices,
  public.router_pricing_cache, public.router_free_tier_ledger
to service_role;
grant select, insert on table
  public.user_roles, public.job_events, public.bench_runs,
  public.agent_hypotheses, public.agent_plans, public.agent_tool_calls
to service_role;
grant select, insert, delete on table public.scans to service_role;
-- Their serial ids. By table: a rollback that re-creates a table names its
-- sequence anew.
do $$
declare
  t text;
begin
  foreach t in array array['public.job_events', 'public.agent_tool_calls', 'public.bench_runs'] loop
    execute format('revoke all on sequence %s from public, anon, authenticated, service_role',
                   pg_get_serial_sequence(t, 'id'));
    execute format('grant usage on sequence %s to service_role', pg_get_serial_sequence(t, 'id'));
  end loop;
end $$;
-- Read by qcompass_forged_row_gate(), and by an operator reviewing a report.
grant select on table
  public._qcompass_origin_reset_20261130100000, public._qcompass_job_cancel_20261130100000,
  public._qcompass_forged_row_baseline_20261130102000
to service_role;

-- 6. Functions.
-- Called through the Data API (src/lib/rateLimit.ts, src/lib/auth.tsx).
grant execute on function public.check_rate_limit(text, double precision, double precision) to anon, authenticated;
grant execute on function public.claim_admin(text), public.accept_tenant_invitation(uuid) to authenticated;
-- Called by the policies on runs (which every policy on a run's rows and
-- objects reads), so by anonymous readers too.
grant execute on function public.is_tenant_member(uuid, uuid) to anon, authenticated;
-- Called by the other policies.
grant execute on function
  public.has_role(uuid, public.app_role), public.tenant_role(uuid, uuid),
  public.qcompass_can_write_run(uuid, uuid), public.qcompass_email_confirmed()
to authenticated;
-- Called by the write guards on tenants and runs and the slug check, as the
-- role that writes.
grant execute on function public.qcompass_privileged_writer(regclass), public.qcompass_text_is_uuid(text)
to authenticated, service_role;
-- The dev guard on the agent tables, which only the server writes.
grant execute on function public.qcompass_user_owned_dev(uuid) to service_role;
-- The job queue and the forged-row report with the helpers it calls.
grant execute on function
  public.claim_next_job(text, public.compute_class[], int), public.reap_expired_jobs(),
  public.heartbeat_job(uuid, text, int, int), public.complete_job(uuid, text, int, jsonb, text),
  public.qcompass_forged_row_report(), public.qcompass_forged_row_gate(),
  public.tenant_role(uuid, uuid), public.qcompass_can_write_run(uuid, uuid)
to service_role;
