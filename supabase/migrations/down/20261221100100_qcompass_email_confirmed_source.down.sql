-- Inverse of 20261221100100_qcompass_email_confirmed_source.sql: claim_admin
-- of 20260426031125 and the two policies of 20260427001133, which read a
-- top-level email_verified claim. The function added there holds no data and
-- is dropped after the policies that use it.

create or replace function public.claim_admin(_email text)
 returns boolean
 language plpgsql
 security definer
 set search_path to 'public'
as $$
declare
  caller_email text;
  caller_id uuid;
  existing_admins int;
begin
  caller_id := auth.uid();
  if caller_id is null then
    return false;
  end if;

  caller_email := lower(coalesce(auth.jwt() ->> 'email', ''));
  if caller_email = '' or caller_email <> lower(_email) then
    return false;
  end if;

  -- Require email-verified callers only.
  if coalesce((auth.jwt() ->> 'email_verified')::boolean, false) is not true then
    return false;
  end if;

  select count(*) into existing_admins
    from public.user_roles
   where role = 'admin'::app_role;

  if existing_admins > 0 then
    -- Bootstrap window closed; route the user to ask an existing admin.
    return false;
  end if;

  insert into public.user_roles (user_id, role, granted_by)
  values (caller_id, 'admin'::app_role, caller_id)
  on conflict (user_id, role) do nothing;

  return true;
end;
$$;

drop policy if exists "verified users insert own audit rows" on public.tool_call_audit;
create policy "verified users insert own audit rows" on public.tool_call_audit
  for insert to authenticated
  with check (
    user_id = auth.uid()
    and coalesce(((auth.jwt() ->> 'email_verified')::boolean), false) = true
    and (tenant_id is null or public.is_tenant_member(tenant_id, auth.uid()))
  );

drop policy if exists "verified users create tenants" on public.tenants;
create policy "verified users create tenants" on public.tenants
  for insert to authenticated
  with check (
    created_by = auth.uid()
    and coalesce(((auth.jwt() ->> 'email_verified')::boolean), false) = true
  );

drop function if exists public.qcompass_email_confirmed();
