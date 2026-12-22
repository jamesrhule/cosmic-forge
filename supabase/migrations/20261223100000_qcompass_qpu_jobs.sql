-- P2-01: jobs at quantum providers, and what they may cost. Additive and
-- idempotent (R13); the inverse is down/20261223100000_qcompass_qpu_jobs.down.sql.
--
--   * public.qpu_jobs: one row per job sent to a provider. The worker writes
--     the row, with the token it sends the provider, before it calls the
--     provider, so a submission whose answer was lost is looked up and never
--     blindly repeated (ucgle_f1/qpu_jobs.py). Raw result, provider job id and
--     calibration snapshot are kept (R7).
--   * public.qpu_spend_ledger: what live jobs cost, reserved before the
--     provider is called and compared with QCOMPASS_MAX_LIVE_SPEND_USD
--     (qcompass_router/spend.py, R8). It outlives the tenant and the job: money
--     spent stays spent.
--   * a cancelled run cancels its provider job: the trigger queues a qpu.poll
--     job that asks the provider to stop it. The API cancels a run in the
--     database only and never talks to a provider.
-- Clients read their own tenant's jobs, without the columns that can name the
-- provider account (handle, raw_result: a Braket ARN holds the AWS account) or
-- are internal (client_token, idle_at); they never write either table and never read
-- the ledger.

do $$
declare
  t text;
begin
  -- A rollback renames a table that holds rows; bring it back.
  foreach t in array array['qpu_jobs', 'qpu_spend_ledger'] loop
    if to_regclass(format('public._deprecated_%s_20261223100000', t)) is not null
       and to_regclass(format('public.%s', t)) is null then
      execute format('alter table public.%I rename to %I', format('_deprecated_%s_20261223100000', t), t);
    end if;
  end loop;
end $$;

create table if not exists public.qpu_jobs (
  id                uuid primary key default gen_random_uuid(),
  tenant_id         uuid not null references public.tenants(id) on delete cascade,
  run_id            text not null references public.runs(id) on delete cascade,
  provider          text not null,
  backend           text not null,
  -- Sent to the provider with the job; the same for every attempt at it.
  client_token      text not null unique,
  -- Without the account: the last part of a Braket ARN. The handle has it all.
  provider_job_id   text,
  state             text not null default 'submitting' check (state in (
                      'submitting', 'submitted', 'queued', 'running',
                      'completed', 'failed', 'cancelled',
                      -- The provider may hold a job we have no id for.
                      'unknown')),
  provider_status   text,
  shots             integer not null check (shots > 0),
  program_sha256    text not null,
  -- 'replica': our loopback stand-in answered; its result is synthetic.
  origin            text not null check (origin in ('live', 'replica')),
  estimate_usd      numeric check (estimate_usd >= 0),
  billed_usd        numeric check (billed_usd >= 0),
  billed_source     text,
  handle            jsonb,
  calibration       jsonb,
  raw_result        jsonb,
  error             text,
  created_at        timestamptz not null default now(),
  submitted_at      timestamptz,
  -- Certainly not running then: before it was first sent, or when the provider was last
  -- asked and answered that it waits. A job billed by time can have run since.
  idle_at           timestamptz not null default now(),
  -- When it was first seen running, which can be long after it started.
  running_at        timestamptz,
  finished_at       timestamptz,
  updated_at        timestamptz not null default now(),
  -- A job the provider confirmed has its id and its handle.
  check (state in ('submitting', 'failed', 'cancelled', 'unknown')
         or (provider_job_id is not null and handle is not null))
);
create index if not exists qpu_jobs_run_idx on public.qpu_jobs(run_id);
create index if not exists qpu_jobs_tenant_idx on public.qpu_jobs(tenant_id, created_at desc);
alter table public.qpu_jobs enable row level security;
drop policy if exists "tenant members read qpu jobs" on public.qpu_jobs;
create policy "tenant members read qpu jobs" on public.qpu_jobs
  for select to authenticated
  using (public.is_tenant_member(tenant_id, auth.uid()));
revoke all on table public.qpu_jobs from public, anon, authenticated, service_role;
grant select, insert, update on table public.qpu_jobs to service_role;
grant select (id, tenant_id, run_id, provider, backend, provider_job_id, state, provider_status,
              shots, program_sha256, origin, estimate_usd, billed_usd, billed_source, calibration,
              error, created_at, submitted_at, running_at, finished_at, updated_at)
  on table public.qpu_jobs to authenticated;

create table if not exists public.qpu_spend_ledger (
  client_token     text primary key,
  tenant_id        uuid references public.tenants(id) on delete set null,
  provider         text not null,
  backend          text not null,
  origin           text not null check (origin in ('live', 'replica')),
  state            text not null default 'reserved' check (state in ('reserved', 'settled', 'released')),
  estimate_usd     numeric not null check (estimate_usd >= 0),
  -- Whose price it is, or why the job is free.
  estimate_basis   text not null,
  settled_usd      numeric check (settled_usd >= 0),
  settled_source   text,
  -- QCOMPASS_MAX_LIVE_SPEND_USD when the job was let through.
  cap_usd          numeric not null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  check ((state = 'settled') = (settled_usd is not null and settled_source is not null))
);
create index if not exists qpu_spend_ledger_open_idx on public.qpu_spend_ledger(origin) where state <> 'released';
-- No policy: only the service reads what the deployment has spent.
alter table public.qpu_spend_ledger enable row level security;
revoke all on table public.qpu_spend_ledger from public, anon, authenticated, service_role;
grant select, insert, update on table public.qpu_spend_ledger to service_role;

create or replace function public.qcompass_cancel_qpu_jobs()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  -- A minute's delay while the submission may still be under way: the worker
  -- stops it at its next heartbeat, and the provider's answer is then in the row. A
  -- job that is billed by the time it runs goes before other work (qpu_jobs.py).
  insert into public.jobs (tenant_id, run_id, kind, payload, compute_class, max_attempts, priority, scheduled_at)
  select q.tenant_id, q.run_id, 'qpu.poll', jsonb_build_object('qpu_job_id', q.id, 'cancel', true),
         'qpu'::public.compute_class, 5,
         case when q.handle #> '{metadata,max_runtime_s}' is null then 100 else 200 end,
         now() + case when q.state = 'submitting' then interval '1 minute' else interval '0' end
    from public.qpu_jobs q
   where q.run_id = new.id and q.state in ('submitting', 'submitted', 'queued', 'running');
  return null;
end;
$$;
revoke all on function public.qcompass_cancel_qpu_jobs() from public, anon, authenticated, service_role;

drop trigger if exists runs_cancel_qpu_jobs on public.runs;
create trigger runs_cancel_qpu_jobs
  after update of status on public.runs
  for each row when (new.status = 'canceled' and old.status is distinct from new.status)
  execute function public.qcompass_cancel_qpu_jobs();
