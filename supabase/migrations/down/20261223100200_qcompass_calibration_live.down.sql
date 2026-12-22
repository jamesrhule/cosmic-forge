-- Inverse of 20261223100200_qcompass_calibration_live.sql.
-- R13: a snapshot read from a provider is a record, so a table or column that holds one
-- stays. The old code needs four figures in every snapshot; a table with a snapshot that
-- lacks one keeps its nullable columns, and applying the up migration again uses them.
do $$
begin
  perform cron.unschedule(jobid) from cron.job where jobname = 'qcompass_calibration_pull_daily';
end $$;

do $$
declare
  used boolean;
begin
  if to_regclass('public.router_calibration_raw') is not null then
    select exists (select 1 from public.router_calibration_raw) into used;
    if used then
      revoke all on table public.router_calibration_raw from anon, authenticated, service_role;
      alter table public.router_calibration_raw rename to _deprecated_router_calibration_raw_20261223100200;
    else
      drop table public.router_calibration_raw;
    end if;
  end if;

  -- The columns are not there if an older migration, which made the table, was rolled
  -- back first; hence the look-up before the question.
  if exists (select 1 from information_schema.columns where table_schema = 'public'
              and table_name = 'router_calibration_devices' and column_name = 'origin') then
    execute 'select exists (select 1 from public.router_calibration_devices where origin <> ''stated'' '
            'or calibrated_at is not null or num_nulls(two_q_error, readout_error, t1_us, t2_us) > 0)' into used;
    if not used then
      drop index if exists public.router_calibration_devices_family_idx;
      alter table public.router_calibration_devices
        drop column if exists origin, drop column if exists source, drop column if exists family,
        drop column if exists calibrated_at, drop column if exists two_q_failed,
        drop column if exists two_q_gates, drop column if exists raw_sha256,
        alter column two_q_error set not null, alter column readout_error set not null,
        alter column t1_us set not null, alter column t2_us set not null;
    end if;
  end if;
end $$;
