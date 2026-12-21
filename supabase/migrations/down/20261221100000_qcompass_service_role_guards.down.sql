-- Inverse of 20261221100000_qcompass_service_role_guards.sql: the previous
-- bodies (claim_next_job of 20260427001133, reap_expired_jobs of
-- 20261031200300, heartbeat_job and complete_job of 20261102105000) and
-- main's EXECUTE on claim_next_job for every role. The other three were
-- already revoked from the clients before this migration and stay so.

create or replace function public.claim_next_job(_worker_id text, _classes public.compute_class[], _lease_seconds int default 60)
returns public.jobs
language plpgsql
security definer
set search_path = public
as $$
declare
  picked public.jobs;
begin
  -- Service-role only: anon/authenticated should never call this directly.
  if auth.role() not in ('service_role') then
    raise exception 'claim_next_job requires service role';
  end if;

  update public.jobs j
     set status = 'running',
         locked_by = _worker_id,
         locked_until = now() + make_interval(secs => _lease_seconds),
         attempts = attempts + 1,
         started_at = coalesce(started_at, now())
   where j.id = (
     select id from public.jobs
      where status = 'queued'
        and scheduled_at <= now()
        and compute_class = any(_classes)
      order by priority desc, scheduled_at asc
      for update skip locked
      limit 1
   )
  returning * into picked;

  return picked;
end;
$$;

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
  if auth.role() not in ('service_role') then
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

create or replace function public.heartbeat_job(_job_id uuid, _worker_id text, _attempt int, _lease_seconds int)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  renewed boolean;
begin
  if auth.role() not in ('service_role') then
    raise exception 'heartbeat_job requires service role';
  end if;
  update public.jobs
     set locked_until = now() + make_interval(secs => _lease_seconds)
   where id = _job_id and locked_by = _worker_id and attempts = _attempt and status = 'running'
  returning true into renewed;
  return coalesce(renewed, false);
end;
$$;

create or replace function public.complete_job(
  _job_id uuid, _worker_id text, _attempt int, _result jsonb, _error text
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  done boolean;
begin
  if auth.role() not in ('service_role') then
    raise exception 'complete_job requires service role';
  end if;

  update public.jobs
     set status = case when _error is null then 'succeeded'::public.job_status else 'failed'::public.job_status end,
         finished_at = now(),
         locked_until = null,
         result = coalesce(_result, result),
         error = _error
   where id = _job_id and status = 'running' and locked_by = _worker_id and attempts = _attempt
  returning true into done;
  return coalesce(done, false);
end;
$$;

grant execute on function public.claim_next_job(text, public.compute_class[], int) to public, anon, authenticated;
