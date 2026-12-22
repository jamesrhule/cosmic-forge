-- Inverse of 20261223100100_qcompass_cost_reconciliation.sql.
-- R13: what a provider billed is a record of money, so the columns that hold one stay,
-- unread, and applying the up migration again uses them. Columns and tables without a
-- value are dropped. A reservation that a bill settled stays settled.
do $$
begin
  perform cron.unschedule(jobid) from cron.job
    where jobname in ('qcompass_pricing_refresh_daily', 'qcompass_qpu_reconcile_hourly');
end $$;
drop function if exists public.qcompass_enqueue_platform_job(text, public.compute_class);
drop function if exists public.qcompass_qpu_bills_due(integer);

do $$
declare
  used boolean;
begin
  if to_regclass('public.router_free_tier_usage') is not null then
    select exists (select 1 from public.router_free_tier_usage) into used;
    if used then
      revoke all on table public.router_free_tier_usage from anon, authenticated, service_role;
      alter table public.router_free_tier_usage rename to _deprecated_router_free_tier_usage_20261223100100;
    else
      drop table public.router_free_tier_usage;
    end if;
  end if;

  -- A column is not there if an older migration, which made its table, was rolled
  -- back first; hence the look-ups before each question.
  if exists (select 1 from information_schema.columns where table_schema = 'public'
              and table_name = 'qpu_spend_ledger' and column_name = 'bill_kind') then
    execute 'select exists (select 1 from public.qpu_spend_ledger where bill_kind is not null)' into used;
    if not used then
      alter table public.qpu_spend_ledger
        drop constraint if exists qpu_spend_ledger_bill_check,
        drop column if exists bill_kind, drop column if exists bill_amount,
        drop column if exists bill_currency, drop column if exists bill_source,
        drop column if exists bill_usage, drop column if exists bill_checks,
        drop column if exists bill_checked_at, drop column if exists bill_next_check_at;
    end if;
  end if;

  if exists (select 1 from information_schema.columns where table_schema = 'public'
              and table_name = 'router_free_tier_ledger' and column_name = 'started_at') then
    execute 'select exists (select 1 from public.router_free_tier_ledger where started_at is not null)' into used;
    if not used then
      alter table public.router_free_tier_ledger
        drop column if exists period, drop column if exists valid_days, drop column if exists started_at;
    end if;
  end if;
end $$;
