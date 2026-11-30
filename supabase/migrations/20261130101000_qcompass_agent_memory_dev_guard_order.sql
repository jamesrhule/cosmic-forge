-- Gate 1 round 5 (lane R5-OPS, DB3 verifier NIT): the dev guard of
-- 20261102120200 no longer depends on migration order. Additive and
-- idempotent (R13); the inverse is
-- down/20261130101000_qcompass_agent_memory_dev_guard_order.down.sql.
--
-- 20261031200400's backfill (every tenant-less agent row to the tenant with
-- slug 'dev') is unconditional, and 20261102120200's triggers stop it only
-- while they exist. Rolling back 20261102120200 and then 20261031200400 and
-- re-applying both re-ran the backfill before the triggers were back, so the
-- owner of a user-owned 'dev' tenant read other customers' agent rows
-- (round 3B DB3 verifier, probe test_devguard_probe.py). Existing migrations
-- are not edited (decision 14), so this one closes every order:
--   * A second trigger on each of the six agent_* tables runs the same guard
--     function, public.qcompass_agent_memory_dev_guard() (20261102120200;
--     no second implementation, R20). While this migration is applied that
--     function cannot be dropped (its drop has no CASCADE), so the down of
--     20261102120200 fails, nothing changes, and the guard is never absent
--     while 20261031200400 is re-run.
--   * When this migration is itself rolled back with the other two and they
--     are re-applied in order, it runs last and moves every agent row off a
--     user-owned 'dev' tenant again, as 20261102100100 did once: tenant_id
--     null (their real tenant is unknown, so null is the only safe owner).
--     Nothing is deleted; the row count is reported with a NOTICE.

do $$
declare
  t text;
  n bigint;
  total bigint := 0;
begin
  foreach t in array array['agent_hypotheses', 'agent_plans', 'agent_approval_tokens',
                           'agent_run_links', 'agent_tool_calls', 'agent_patches'] loop
    if exists (select 1 from information_schema.columns where table_schema = 'public'
                and table_name = t and column_name = 'tenant_id') then
      execute format(
        'update public.%I a set tenant_id = null where public.qcompass_user_owned_dev(a.tenant_id)', t);
      get diagnostics n = row_count;
      total := total + n;
    end if;
    execute format('drop trigger if exists %I on public.%I', t || '_dev_guard_order', t);
    execute format(
      'create trigger %I before insert or update on public.%I '
      'for each row execute function public.qcompass_agent_memory_dev_guard()', t || '_dev_guard_order', t);
  end loop;
  if total > 0 then
    raise notice 'agent memory: % row(s) assigned to a user-owned ''dev'' tenant set back to tenant_id null', total;
  end if;
end $$;
