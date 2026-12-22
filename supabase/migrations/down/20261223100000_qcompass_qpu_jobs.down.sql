-- Inverse of 20261223100000_qcompass_qpu_jobs.sql.
-- R13: a table that holds rows is never dropped. It is renamed out of the way
-- and unreachable, and applying the up migration again brings it back, so a
-- rollback loses no provider job id and no record of money spent. An empty
-- table is dropped.
--
-- Before rolling back a deployment with QPU workers: stop them. Jobs still at a
-- provider are no longer polled, and cancelling a run no longer cancels them.
drop trigger if exists runs_cancel_qpu_jobs on public.runs;
drop function if exists public.qcompass_cancel_qpu_jobs();
do $$
declare
  t text;
  used boolean;
begin
  foreach t in array array['qpu_jobs', 'qpu_spend_ledger'] loop
    if to_regclass(format('public.%s', t)) is null then
      continue;
    end if;
    execute format('select exists (select 1 from public.%I)', t) into used;
    if used then
      execute format('revoke all on table public.%I from anon, authenticated, service_role', t);
      execute format('alter table public.%I rename to %I', t, format('_deprecated_%s_20261223100000', t));
    else
      execute format('drop table public.%I', t);
    end if;
  end loop;
end $$;
