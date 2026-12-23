-- W2-RES-API, critic-incidents: a dead-lettered job's incident names nobody
-- and closes itself. Additive and idempotent (R13); the inverse is
-- down/20261222150000_qcompass_dead_letter_incident.down.sql.
--
-- public.system_incidents is readable by everyone (it is the /status page).
-- The janitor wrote one row per dead-lettered job with the tenant's job and
-- run ids in it, and /api/public/status answered 503 until an admin resolved
-- each. PLAN P3-02 asks for the row, so there still is one: a single open
-- incident for the queue, without ids, that the janitor resolves once no job
-- has been dead-lettered for 15 minutes. An admin who sets another status
-- takes it over; the janitor then leaves it open.
--
-- Nothing is lost: public.jobs keeps each job with its run, attempts and
-- "dead-letter: ..." error, readable by its tenant and the service role.

create or replace function public.reap_expired_jobs()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  j public.jobs;
  n integer := 0;
  -- The janitor's own incident; an admin who takes it over changes its status.
  incident constant text := 'Background jobs interrupted';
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
      if not exists (
        select 1 from public.system_incidents where title = incident and status <> 'resolved'
      ) then
        insert into public.system_incidents (title, severity, status, body)
        values (
          incident, 'minor', 'investigating',
          'A background job ended because its worker stopped responding. Whoever started it sees this on the '
          'job''s own page. This incident closes by itself once no job has ended this way for 15 minutes.'
        );
      end if;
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

  if exists (
    select 1 from public.system_incidents where title = incident and status = 'investigating'
  ) and not exists (
    select 1 from public.jobs
     where status = 'failed' and error like 'dead-letter:%' and finished_at > now() - interval '15 minutes'
  ) then
    update public.system_incidents set status = 'resolved', resolved_at = now()
     where title = incident and status = 'investigating';
  end if;
  return n;
end;
$$;

-- The rows the previous version wrote, with the ids in title and body.
update public.system_incidents
   set title = 'Background jobs interrupted',
       body = 'A background job ended because its worker stopped responding.',
       status = 'resolved',
       resolved_at = coalesce(resolved_at, now())
 where title ~ '^Job [0-9a-f-]{36} dead-lettered$';
