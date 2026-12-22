-- Inverse of 20261222150000_qcompass_dead_letter_incident.sql: the janitor of
-- 20261221100000. The incidents whose text that migration replaced keep the
-- neutral text; the ids are in public.jobs.

create or replace function public.reap_expired_jobs()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  j public.jobs;
  n integer := 0;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'reap_expired_jobs requires service role';
  end if;
  for j in
    select * from public.jobs
     where status = 'running' and locked_until < now()
     for update skip locked
  loop
    if j.attempts >= j.max_attempts then
      update public.jobs
         set status = 'failed', finished_at = now(), locked_by = null, locked_until = null,
             error = format('dead-letter: lease expired after %s attempt(s)', j.attempts)
       where id = j.id;
      insert into public.system_incidents (title, severity, status, body)
      values (
        format('Job %s dead-lettered', j.id),
        'minor', 'investigating',
        format('Job %s (kind %s, run %s, class %s) lost its lease %s time(s) and reached max_attempts=%s.',
               j.id, j.kind, coalesce(j.run_id, '-'), j.compute_class, j.attempts, j.max_attempts)
      );
      if j.run_id is not null then
        -- SF1: the run ends too, and its streams see a terminal event.
        update public.runs
           set status = 'failed', completed_at = now(), updated_at = now()
         where id = j.run_id and tenant_id = j.tenant_id
           and status not in ('completed', 'failed', 'canceled');
        if found then
          insert into public.job_events (job_id, run_id, tenant_id, type, payload)
          values (j.id, j.run_id, j.tenant_id, 'status',
                  jsonb_build_object('type', 'status', 'status', 'failed', 'at', now()));
        end if;
      end if;
    else
      update public.jobs
         set status = 'queued', locked_by = null, locked_until = null, scheduled_at = now()
       where id = j.id;
    end if;
    n := n + 1;
  end loop;
  return n;
end;
$$;
