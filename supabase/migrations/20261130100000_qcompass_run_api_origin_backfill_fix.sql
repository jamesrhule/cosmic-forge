-- Gate 1 round 5 (lane R5-OPS, DB3 verifier residual): the API-origin
-- backfill of 20261102120000 marked a run 'api' when it had a public.jobs
-- row of its tenant. Until 20261031200100 main's policy "tenant members
-- enqueue jobs" let any member insert such a row, so on a database with
-- main-era rows a member could plant a 'completed' run, a forged result and
-- a job, leave (author_user_id is ON DELETE SET NULL), and the backfill made
-- the run an API run: served by GET /api/qcompass/.../runs/<id> and absent
-- from qcompass_forged_row_report.
--
-- The product database is qcompass-staging, new and empty (LEDGER
-- Decision 20), and every migration reaches it in one run, so there the
-- backfill ran on an empty table and marked nothing. This migration makes
-- the outcome right on any database: a run stays 'api' only when the API's
-- own evidence exists, a public.job_events row of its tenant.
-- JobQueue.enqueue_run writes the run, its job and a 'queued' event in one
-- transaction; job_events (20261031180000) has never had a client insert
-- policy, so no client could ever write one. Every other 'api' run is set
-- back to 'client'. Each one it resets has no author (that is what the
-- backfill required), so qcompass_forged_row_report lists it as
-- client_run_without_author, and its id is kept in
-- public._qcompass_origin_reset_20261130100000 for the down migration.
--
-- Additive and idempotent (R13); the inverse is
-- down/20261130100000_qcompass_run_api_origin_backfill_fix.down.sql, which
-- marks the recorded runs 'api' again.

create table if not exists public._qcompass_origin_reset_20261130100000 (
  run_id text primary key,
  tenant_id uuid,
  reset_at timestamptz not null default now()
);
alter table public._qcompass_origin_reset_20261130100000 enable row level security;
revoke all on table public._qcompass_origin_reset_20261130100000 from public;
revoke all on table public._qcompass_origin_reset_20261130100000 from anon, authenticated;
grant select on table public._qcompass_origin_reset_20261130100000 to service_role;

do $$
declare
  n bigint;
begin
  -- Runs as the owner, so runs_origin_guard (20261102120000) lets it through.
  with reset as (
    update public.runs r
       set origin = 'client'
     where r.origin = 'api'
       and not exists (
         select 1 from public.job_events e
          where e.run_id = r.id and e.tenant_id = r.tenant_id
       )
    returning r.id, r.tenant_id
  )
  insert into public._qcompass_origin_reset_20261130100000 (run_id, tenant_id)
  select id, tenant_id from reset
  on conflict (run_id) do nothing;
  get diagnostics n = row_count;
  if n > 0 then
    raise notice 'runs.origin: % run(s) marked api without an API job event set back to client; qcompass_forged_row_report lists them', n;
  end if;
end $$;
