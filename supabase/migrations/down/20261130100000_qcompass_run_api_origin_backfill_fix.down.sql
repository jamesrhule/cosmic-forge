-- Inverse of 20261130100000_qcompass_run_api_origin_backfill_fix.sql: the
-- runs it set back to 'client' are marked 'api' again, as
-- 20261102120000's backfill left them; the jobs it cancelled get back the
-- status, finished_at and error they had (a job someone changed since, i.e.
-- no longer 'cancelled' with this migration's error, is left alone). Its two
-- bookkeeping tables go; they hold only ids and values copied from
-- public.runs and public.jobs, no user data (R13).
do $$
begin
  if to_regclass('public._qcompass_origin_reset_20261130100000') is not null then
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
