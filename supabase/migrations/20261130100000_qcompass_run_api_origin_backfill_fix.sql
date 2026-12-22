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
-- the outcome right on any database.
--
-- 1. A run stays 'api' only with the API's enqueue evidence: a
--    public.job_events row of the run's own tenant with type 'status' and
--    payload status 'queued'. JobQueue.enqueue_run writes the run, its job
--    and that event in one transaction, and nothing else writes it: the
--    worker's handlers write 'running', 'completed' and progress/log events,
--    Worker._fail a 'log' and a 'failed' event, reap_expired_jobs
--    (20261031200300) 'failed', cancel_run 'canceled'. Those other writers
--    also act on a job a member planted (round-5 follow-up: a worker that
--    claimed a planted job wrote a 'log' event, which the first version of
--    this file took as evidence). job_events (20261031180000) has never had
--    a client insert policy, so no client could write any event itself.
--    Every other 'api' run is set back to 'client'. Each one it resets has no
--    author (that is what the backfill required), so
--    qcompass_forged_row_report lists it as client_run_without_author, and
--    its id is kept in public._qcompass_origin_reset_20261130100000 for the
--    down migration.
-- 2. Queued or running jobs without that evidence for their own job id are
--    jobs a member inserted under main's "tenant members enqueue jobs" (any
--    kind, payload, compute class, priority, max_attempts, run id, and a
--    scheduled_at in the future). A worker would still run them with the
--    service role, past plan limits and scopes (SEC-H2). They are cancelled
--    (status 'cancelled', finished_at, an error naming this migration),
--    never deleted; heartbeat_job and complete_job act on running jobs only,
--    so a worker holding one stops. Each is recorded, with the status,
--    finished_at and error it had, in
--    public._qcompass_job_cancel_20261130100000 for the down migration.
--
-- When it runs (Wave 2, lane W2-BASE, ops5-backfill-reapply). The missing
-- enqueue event says "planted" about main-era rows only. An operator may
-- prune job_events, and then the API's own runs and queued jobs have none
-- either; running this file again took them for planted ones. So:
--   * with its bookkeeping tables in place this file has done its work, and
--     running it again changes nothing;
--   * its down hands over, in public._qcompass_origin_verified_20261130100000,
--     the ids of the 'api' runs and the queued or running jobs it had left
--     standing. Applying it again leaves those alone, judges every other row
--     by its event as the first time, and drops that table.
-- Since 20261031200100 and 20261102120000 no client can add to either kind.
--
-- Additive and idempotent (R13); the inverse is
-- down/20261130100000_qcompass_run_api_origin_backfill_fix.down.sql, which
-- marks the recorded runs 'api' again and gives the recorded jobs back
-- their status, finished_at and error.

do $$
declare
  n bigint;
begin
  if to_regclass('public._qcompass_origin_reset_20261130100000') is not null then
    return;  -- applied
  end if;

  create table public._qcompass_origin_reset_20261130100000 (
    run_id text primary key,
    tenant_id uuid,
    reset_at timestamptz not null default now()
  );
  create table public._qcompass_job_cancel_20261130100000 (
    job_id uuid primary key,
    previous_status text not null,
    previous_finished_at timestamptz,
    previous_error text,
    cancelled_at timestamptz not null default now()
  );
  -- As the down migration writes it; empty the first time.
  create table if not exists public._qcompass_origin_verified_20261130100000 (
    object text not null check (object in ('run', 'job')),
    ref text not null,
    tenant_id uuid not null,
    primary key (object, ref)
  );

  -- Runs as the owner, so runs_origin_guard (20261102120000) lets it through.
  with reset as (
    update public.runs r
       set origin = 'client'
     where r.origin = 'api'
       and not exists (
         select 1 from public.job_events e
          where e.run_id = r.id and e.tenant_id = r.tenant_id
            and e.type = 'status' and e.payload->>'status' = 'queued'
       )
       and not exists (
         select 1 from public._qcompass_origin_verified_20261130100000 v
          where v.object = 'run' and v.ref = r.id and v.tenant_id = r.tenant_id
       )
    returning r.id, r.tenant_id
  )
  insert into public._qcompass_origin_reset_20261130100000 (run_id, tenant_id)
  select id, tenant_id from reset;
  get diagnostics n = row_count;
  if n > 0 then
    raise notice 'runs.origin: % run(s) marked api without the API''s enqueue event set back to client; qcompass_forged_row_report lists them', n;
  end if;

  with planted as (
    select j.id, j.status::text as status, j.finished_at, j.error
      from public.jobs j
     where j.status in ('queued', 'running')
       and not exists (
         select 1 from public.job_events e
          where e.job_id = j.id and e.tenant_id = j.tenant_id
            and e.type = 'status' and e.payload->>'status' = 'queued'
       )
       and not exists (
         select 1 from public._qcompass_origin_verified_20261130100000 v
          where v.object = 'job' and v.ref = j.id::text and v.tenant_id = j.tenant_id
       )
       for update of j
  ), recorded as (
    insert into public._qcompass_job_cancel_20261130100000
           (job_id, previous_status, previous_finished_at, previous_error)
    select id, status, finished_at, error from planted
    returning job_id
  )
  update public.jobs j
     set status = 'cancelled', finished_at = now(),
         error = 'cancelled by migration 20261130100000: no API enqueue event'
    from recorded x
   where x.job_id = j.id;
  get diagnostics n = row_count;
  if n > 0 then
    raise notice 'jobs: % queued or running job(s) without the API''s enqueue event cancelled (kept; listed in public._qcompass_job_cancel_20261130100000)', n;
  end if;

  drop table public._qcompass_origin_verified_20261130100000;
end $$;

alter table public._qcompass_origin_reset_20261130100000 enable row level security;
revoke all on table public._qcompass_origin_reset_20261130100000 from public;
revoke all on table public._qcompass_origin_reset_20261130100000 from anon, authenticated;
grant select on table public._qcompass_origin_reset_20261130100000 to service_role;

alter table public._qcompass_job_cancel_20261130100000 enable row level security;
revoke all on table public._qcompass_job_cancel_20261130100000 from public;
revoke all on table public._qcompass_job_cancel_20261130100000 from anon, authenticated;
grant select on table public._qcompass_job_cancel_20261130100000 to service_role;
