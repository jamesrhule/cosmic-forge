-- Inverse of 20261130100000_qcompass_run_api_origin_backfill_fix.sql: the
-- runs it set back to 'client' are marked 'api' again, as
-- 20261102120000's backfill left them; the jobs it cancelled get back the
-- status, finished_at and error they had (a job someone changed since, i.e.
-- no longer 'cancelled' with this migration's error, is left alone). Its two
-- bookkeeping tables go; they hold only ids and values copied from
-- public.runs and public.jobs, no user data (R13).
--
-- First it lists what the migration had left standing, by id, for the up to
-- read when it is applied again (which drops the list): job_events may have
-- been pruned by then. An operator who will not apply it again can drop
-- public._qcompass_origin_verified_20261130100000; no API role can read it.
do $$
begin
  if to_regclass('public._qcompass_origin_reset_20261130100000') is not null then
    create table public._qcompass_origin_verified_20261130100000 (
      object text not null check (object in ('run', 'job')),
      ref text not null,
      tenant_id uuid not null,
      primary key (object, ref)
    );
    alter table public._qcompass_origin_verified_20261130100000 enable row level security;
    revoke all on table public._qcompass_origin_verified_20261130100000
      from public, anon, authenticated, service_role;
    insert into public._qcompass_origin_verified_20261130100000 (object, ref, tenant_id)
    select 'run', r.id, r.tenant_id from public.runs r where r.origin = 'api' and r.tenant_id is not null
    union all
    select 'job', j.id::text, j.tenant_id from public.jobs j where j.status in ('queued', 'running');

    update public.runs r
       set origin = 'api'
      from public._qcompass_origin_reset_20261130100000 x
     where x.run_id = r.id and r.origin = 'client';
    drop table public._qcompass_origin_reset_20261130100000;
  end if;
  if to_regclass('public._qcompass_job_cancel_20261130100000') is not null then
    update public.jobs j
       set status = x.previous_status::public.job_status,
           finished_at = x.previous_finished_at,
           error = x.previous_error
      from public._qcompass_job_cancel_20261130100000 x
     where x.job_id = j.id
       and j.status = 'cancelled'
       and j.error = 'cancelled by migration 20261130100000: no API enqueue event';
    drop table public._qcompass_job_cancel_20261130100000;
  end if;
end $$;
