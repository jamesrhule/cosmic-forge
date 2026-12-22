-- Inverse of 20261130101000_qcompass_agent_memory_dev_guard_order.sql: the
-- six extra triggers. They hold no data (R13). Rows the up migration moved
-- off a user-owned 'dev' tenant stay tenant-less: handing them back would
-- show other customers' agent memory to that tenant's owner (as the down of
-- 20261102100100 decided).
do $$
declare
  t text;
begin
  foreach t in array array['agent_hypotheses', 'agent_plans', 'agent_approval_tokens',
                           'agent_run_links', 'agent_tool_calls', 'agent_patches'] loop
    execute format('drop trigger if exists %I on public.%I', t || '_dev_guard_order', t);
  end loop;
end $$;
