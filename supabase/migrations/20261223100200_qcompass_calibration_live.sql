-- P2-03: calibration read from the providers once a day. Additive and idempotent (R13);
-- the inverse is down/20261223100200_qcompass_calibration_live.down.sql.
--
--   * public.router_calibration_devices says where each snapshot comes from and when
--     the provider made it. A figure a provider does not publish is null; it is never
--     filled in (qcompass_router/calibration_sources.py).
--   * public.router_calibration_raw keeps the document a snapshot was read from, by its
--     SHA-256, so that the calibration of a hardware result can be looked at again (R7).
--   * pg_cron queues the daily read. The job runs on the class `qpu`: only that image has
--     the providers' SDKs, and only that worker their keys. It uses no quantum time.
-- Clients may read the snapshots, as before. The documents are for the service only.

do $$
begin
  -- A rollback renames a table that holds rows; bring it back.
  if to_regclass('public._deprecated_router_calibration_raw_20261223100200') is not null
     and to_regclass('public.router_calibration_raw') is null then
    alter table public._deprecated_router_calibration_raw_20261223100200 rename to router_calibration_raw;
  end if;
end $$;

alter table public.router_calibration_devices
  alter column two_q_error drop not null,
  alter column readout_error drop not null,
  alter column t1_us drop not null,
  alter column t2_us drop not null,
  -- 'live': our daily read of the provider. 'upstream': the provider's figures, recorded
  -- and published by someone else. 'stated': entered by a caller. 'seed': typed-in
  -- examples. 'replica': our stand-in for a provider, synthetic (R7). The last two never
  -- count for the drift gate.
  add column if not exists origin text not null default 'stated'
    check (origin in ('live', 'upstream', 'stated', 'seed', 'replica')),
  add column if not exists source text not null default '',
  -- The router's name for a processor family, where a job is sent to one: 'ibm_heron'.
  add column if not exists family text,
  -- When the provider says it last updated the calibration; recorded_at is when it was read.
  add column if not exists calibrated_at timestamptz,
  -- Pairs of qubits with a two-qubit gate, and how many of them are out of service.
  add column if not exists two_q_gates integer check (two_q_gates >= 0),
  add column if not exists two_q_failed integer check (two_q_failed between 0 and two_q_gates),
  add column if not exists raw_sha256 text check (raw_sha256 ~ '^[0-9a-f]{64}$');
create index if not exists router_calibration_devices_family_idx
  on public.router_calibration_devices (provider, family, recorded_at) where family is not null;

create table if not exists public.router_calibration_raw (
  sha256     text primary key check (sha256 ~ '^[0-9a-f]{64}$'),
  provider   text not null,
  backend    text not null,
  document   text not null,
  stored_at  timestamptz not null default now()
);
alter table public.router_calibration_raw enable row level security;
revoke all on table public.router_calibration_raw from public, anon, authenticated, service_role;
grant select, insert on table public.router_calibration_raw to service_role;

do $$
begin
  perform cron.unschedule(jobid) from cron.job where jobname = 'qcompass_calibration_pull_daily';
end $$;
select cron.schedule(
  'qcompass_calibration_pull_daily', '11 5 * * *',
  $$select public.qcompass_enqueue_platform_job('calibration.pull', 'qpu');$$
);
