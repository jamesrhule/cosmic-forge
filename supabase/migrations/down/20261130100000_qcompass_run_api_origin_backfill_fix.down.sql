-- Inverse of 20261130100000_qcompass_run_api_origin_backfill_fix.sql: the
-- runs it set back to 'client' are marked 'api' again, as
-- 20261102120000's backfill left them, and its bookkeeping table goes. The
-- table holds only ids copied from public.runs, no user data (R13).
do $$
begin
  if to_regclass('public._qcompass_origin_reset_20261130100000') is not null then
    update public.runs r
       set origin = 'api'
      from public._qcompass_origin_reset_20261130100000 x
     where x.run_id = r.id and r.origin = 'client';
    drop table public._qcompass_origin_reset_20261130100000;
  end if;
end $$;
