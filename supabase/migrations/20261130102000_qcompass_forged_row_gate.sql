-- Gate 1 round 5 (lane R5-OPS follow-up, verifier MEDIUM): which rows of
-- qcompass_forged_row_report fail the deploy (LEDGER Decision-by-build 6, as
-- amended). Additive and idempotent (R13); the inverse is
-- down/20261130102000_qcompass_forged_row_gate.down.sql, which drops the
-- function and the baseline table (ids only, no user data).
--
-- Decision-by-build 6 failed the staging deploy on any non-empty report. But
-- four of its kinds are what routine tenant operations produce after the
-- Gate 1 guards exist: run_author_not_a_writer (an author removed from or
-- demoted in the tenant; any owner or admin can do it),
-- storage_object_of_such_run (an object under such a run),
-- client_run_without_author (an author's account deleted) and
-- tenant_tier_not_free (a tier billing sets; since tenants_write_guard,
-- 20261102100000, only privileged writers set tiers). One member's removal
-- stopped every later deploy until someone edited product rows by SQL.
--
-- The deploy now fails only on rows the guards cannot have produced since
-- they exist:
--   * job_tenant_differs_from_run, whenever it was made: since
--     20261031200100 only the API inserts jobs, and JobQueue.enqueue_run
--     writes the run and its job with one tenant in one transaction (both
--     cascade with the tenant). It is not proof of a forgery where members
--     inserted jobs before that (main's "tenant members enqueue jobs"): one
--     who has since moved their own client run to another tenant they write in
--     ("authors update own runs") made such a row too. It blocks either way,
--     for a person to look at. Likewise any kind added to the report later,
--     until it is classified here (fail closed);
--   * a row of the other kinds that existed when the guards were applied:
--     a run, a storage object under a run, or a tenant's paid tier listed in
--     public._qcompass_forged_row_baseline_20261130102000.
-- Every other report row is a warning: the deploy job prints counts by kind.
--
-- Why a baseline and not created_at: runs.created_at is chosen by the
-- client on insert (main's policies and today's; the column only defaults to
-- now()), so a pre-guard forgery could be dated after the guards and a
-- member could date a run before them and then leave, failing every deploy.
-- The migration runner records no time of application either. The
-- baseline is written by the database when this migration runs, which on
-- every database without the round-2/3B migrations (qcompass-staging and any
-- main-era database) is the same run that applies the guards. On qcompass-
-- staging (new and empty, LEDGER Decision 20) it is empty. It is written
-- only when its table is created, so re-running this file adds nothing; a
-- down and re-apply writes it afresh (every row existing then is treated as
-- pre-guard, the conservative reading). A reviewed baseline row can be
-- deleted by an operator to stop it blocking; that deletes no product data.

do $$
begin
  if to_regclass('public._qcompass_forged_row_baseline_20261130102000') is null then
    create table public._qcompass_forged_row_baseline_20261130102000 (
      object text not null check (object in ('run', 'storage_object', 'paid_tier')),
      ref text not null,
      recorded_at timestamptz not null default now(),
      primary key (object, ref)
    );
    insert into public._qcompass_forged_row_baseline_20261130102000 (object, ref)
    select 'run', r.id from public.runs r
    union
    select 'storage_object', o.bucket_id || '/' || o.name
      from storage.objects o
     where o.bucket_id in ('run-artifacts', 'viz-timelines') and o.name is not null
    union
    select 'paid_tier', t.id::text from public.tenants t
     where t.subscription_tier::text <> 'free';
  end if;
end $$;

alter table public._qcompass_forged_row_baseline_20261130102000 enable row level security;
revoke all on table public._qcompass_forged_row_baseline_20261130102000 from public;
revoke all on table public._qcompass_forged_row_baseline_20261130102000 from anon, authenticated;
grant select on table public._qcompass_forged_row_baseline_20261130102000 to service_role;

create or replace function public.qcompass_forged_row_gate()
returns table (kind text, ref text, tenant_id uuid, detail text, blocking boolean)
language sql
stable
set search_path = public
as $$
  select f.kind, f.ref, f.tenant_id, f.detail,
         case f.kind
           when 'run_author_not_a_writer' then exists (
             select 1 from public._qcompass_forged_row_baseline_20261130102000 b
              where b.object = 'run' and b.ref = f.ref)
           when 'client_run_without_author' then exists (
             select 1 from public._qcompass_forged_row_baseline_20261130102000 b
              where b.object = 'run' and b.ref = f.ref)
           when 'storage_object_of_such_run' then exists (
             select 1 from public._qcompass_forged_row_baseline_20261130102000 b
              where b.object = 'storage_object' and b.ref = f.ref)
           when 'tenant_tier_not_free' then exists (
             select 1 from public._qcompass_forged_row_baseline_20261130102000 b
              where b.object = 'paid_tier' and b.ref = f.ref)
           else true
         end
    from public.qcompass_forged_row_report() f
$$;

revoke all on function public.qcompass_forged_row_gate() from public;
revoke all on function public.qcompass_forged_row_gate() from anon, authenticated;
grant execute on function public.qcompass_forged_row_gate() to service_role;

do $$
declare
  n bigint;
begin
  select count(*) into n from public.qcompass_forged_row_gate() where blocking;
  if n > 0 then
    raise notice 'qcompass_forged_row_gate: % row(s) block the deploy (select * from public.qcompass_forged_row_gate() where blocking)', n;
  end if;
end $$;
