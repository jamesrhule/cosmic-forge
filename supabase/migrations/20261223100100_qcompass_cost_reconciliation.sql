-- P2-02: what a job at a quantum provider cost, compared with what was reserved for
-- it; free tiers that renew; and the platform's own scheduled jobs. Additive and
-- idempotent (R13); the inverse is
-- down/20261223100100_qcompass_cost_reconciliation.down.sql.
--
--   * public.qpu_spend_ledger gains what the provider said about the job's cost
--     (qcompass_router/reconcile.py). A bill in USD replaces the reservation. A
--     price worked out from reported usage never lowers it, because it is not a
--     bill, and an amount in another currency is recorded and not converted.
--   * public.router_free_tier_ledger gains the tier's period, and
--     public.router_free_tier_usage every use with the moment it comes back
--     (qcompass_router/free_tier.py). A balance is their difference: nothing resets
--     it. A use names its job, so the same job is counted once.
--   * public.qcompass_qpu_bills_due() names the ended jobs whose bill is to be read.
--   * public.qcompass_enqueue_platform_job() queues a job of the deployment itself,
--     in a tenant without members, and pg_cron calls it: the price lists daily, the
--     bills hourly when one is due. P2-03's calibration job uses it too.
-- Only the service reads the ledger and the uses. A tenant sees its job's bill in
-- public.qpu_jobs (billed_usd, billed_source).

do $$
begin
  -- A rollback renames a table that holds rows; bring it back.
  if to_regclass('public._deprecated_router_free_tier_usage_20261223100100') is not null
     and to_regclass('public.router_free_tier_usage') is null then
    alter table public._deprecated_router_free_tier_usage_20261223100100 rename to router_free_tier_usage;
  end if;
end $$;

-- ── The bill beside the reservation ─────────────────────────────────────
alter table public.qpu_spend_ledger
  -- 'billed': the provider's amount for this job. 'metered': its usage at the
  -- published rate, not a bill. 'unpublished': it states neither. 'pending': not yet.
  add column if not exists bill_kind text
    check (bill_kind in ('billed', 'metered', 'pending', 'unpublished')),
  add column if not exists bill_amount numeric check (bill_amount >= 0),
  add column if not exists bill_currency text,
  add column if not exists bill_source text,
  add column if not exists bill_usage jsonb,
  add column if not exists bill_checks integer not null default 0,
  add column if not exists bill_checked_at timestamptz,
  add column if not exists bill_next_check_at timestamptz;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'qpu_spend_ledger_bill_check'
                 and conrelid = 'public.qpu_spend_ledger'::regclass) then
    alter table public.qpu_spend_ledger add constraint qpu_spend_ledger_bill_check
      check ((bill_amount is null) = (bill_currency is null) and (bill_kind is null or bill_source is not null));
  end if;
end $$;

-- ── Free tiers ──────────────────────────────────────────────────────────
alter table public.router_free_tier_ledger
  add column if not exists period text not null default 'none'
    check (period in ('none', 'rolling_28d', 'calendar_month', 'one_off')),
  -- A credit that expires: this many days after started_at, which a person states.
  add column if not exists valid_days integer check (valid_days > 0),
  add column if not exists started_at timestamptz;
comment on column public.router_free_tier_ledger.units is
  'The allowance, or the balance somebody stated. What is left is this less the uses in router_free_tier_usage that have not come back.';

create table if not exists public.router_free_tier_usage (
  id             uuid primary key default gen_random_uuid(),
  account        text not null,
  tier_name      text not null,
  -- The job, as in public.qpu_jobs.client_token; null for an entry by hand.
  client_token   text,
  units          double precision not null check (units > 0),
  -- False for an amount that was assumed, not reported by the provider.
  measured       boolean not null,
  used_at        timestamptz not null,
  -- When the allowance has it back; null for never.
  comes_back_at  timestamptz,
  foreign key (account, tier_name)
    references public.router_free_tier_ledger(account, tier_name) on delete cascade,
  unique (account, tier_name, client_token)
);
alter table public.router_free_tier_usage enable row level security;
revoke all on table public.router_free_tier_usage from public, anon, authenticated, service_role;
grant select, insert on table public.router_free_tier_usage to service_role;

-- ── Which bills to read now ─────────────────────────────────────────────
create or replace function public.qcompass_qpu_bills_due(_limit integer default 50)
returns setof uuid
language sql
stable
security invoker
set search_path = public
as $$
  select j.id
    from public.qpu_jobs j
    join public.qpu_spend_ledger l on l.client_token = j.client_token
   where j.state in ('completed', 'failed', 'cancelled', 'unknown')
     and j.handle is not null
     and l.state <> 'released'
     and (l.bill_kind is null or l.bill_kind = 'pending')
     and coalesce(l.bill_next_check_at, j.finished_at) <= now()
   order by coalesce(l.bill_next_check_at, j.finished_at)
   limit _limit
$$;
revoke all on function public.qcompass_qpu_bills_due(integer) from public, anon, authenticated, service_role;
grant execute on function public.qcompass_qpu_bills_due(integer) to service_role;

-- ── The platform's own jobs ─────────────────────────────────────────────
create or replace function public.qcompass_enqueue_platform_job(_kind text, _class public.compute_class)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  -- Every job has a tenant. This one has no members, so no client sees its jobs.
  platform constant uuid := '00000000-0000-4000-8000-000000000001';
  job uuid;
begin
  insert into public.tenants (id, name, slug)
  values (platform, 'QCompass platform', 'qcompass-platform-' || substr(md5(random()::text), 1, 8))
  on conflict (id) do nothing;
  -- At most one of a kind waits or runs: a deployment without a worker of the class
  -- does not collect them.
  perform pg_advisory_xact_lock(hashtextextended('qcompass_platform_job:' || _kind, 0));
  if exists (select 1 from public.jobs
              where tenant_id = platform and kind = _kind and status in ('queued', 'running')) then
    return null;
  end if;
  insert into public.jobs (tenant_id, kind, compute_class) values (platform, _kind, _class)
  returning id into job;
  return job;
end;
$$;
revoke all on function public.qcompass_enqueue_platform_job(text, public.compute_class)
  from public, anon, authenticated, service_role;

do $$
begin
  perform cron.unschedule(jobid) from cron.job
    where jobname in ('qcompass_pricing_refresh_daily', 'qcompass_qpu_reconcile_hourly');
end $$;
select cron.schedule(
  'qcompass_pricing_refresh_daily', '41 4 * * *',
  $$select public.qcompass_enqueue_platform_job('pricing.refresh', 'cpu');$$
);
select cron.schedule(
  'qcompass_qpu_reconcile_hourly', '26 * * * *',
  $$select public.qcompass_enqueue_platform_job('qpu.reconcile', 'qpu')
     where exists (select 1 from public.qcompass_qpu_bills_due(1));$$
);
