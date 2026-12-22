-- Gate 1 final review (lane G1-DB, critic-supabase-shim): "this caller's
-- email is confirmed" is read from auth.users, never from the token.
-- Additive and idempotent (R13); the inverse is
-- down/20261221100100_qcompass_email_confirmed_source.down.sql.
--
-- claim_admin (20260426031125), "verified users insert own audit rows" and
-- "verified users create tenants" (20260427001133) tested
--   (auth.jwt() ->> 'email_verified')::boolean
-- A Supabase access token has no such claim (Supabase docs, "JWT Claims
-- Reference"; supabase/auth internal/tokens/service.go, AccessTokenClaims:
-- email, phone, app_metadata, user_metadata, role, aal, amr, session_id,
-- is_anonymous). So on a real project all three refused everyone: the
-- first-admin claim always returned false and no tool-call audit row was
-- ever written. The copy some projects carry in user_metadata must not be
-- used either: the user can edit it (auth.updateUser).
--
-- auth.users.email_confirmed_at is the source of truth: Supabase Auth sets
-- it when the address is proven (link, code, or a provider that verified
-- it). The table owner (postgres) may read it on a hosted project; the
-- clients may not, so the read sits in a SECURITY DEFINER function without
-- arguments, which answers only for the caller.

create or replace function public.qcompass_email_confirmed()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from auth.users u
     where u.id = auth.uid() and u.email_confirmed_at is not null
  )
$$;
revoke all on function public.qcompass_email_confirmed() from public, anon, authenticated, service_role;
grant execute on function public.qcompass_email_confirmed() to authenticated;

-- Same contract as 20260426031125: true only for a signed-in caller who
-- names their own, confirmed email while no admin exists. `is distinct
-- from`: a null _email no longer passes the comparison.
create or replace function public.claim_admin(_email text)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  caller_id uuid := auth.uid();
  confirmed_email text;
begin
  if caller_id is null then
    return false;
  end if;

  select lower(u.email) into confirmed_email
    from auth.users u
   where u.id = caller_id and u.email_confirmed_at is not null;
  if coalesce(confirmed_email, '') = '' or confirmed_email is distinct from lower(_email) then
    return false;
  end if;

  if exists (select 1 from public.user_roles where role = 'admin'::public.app_role) then
    -- Bootstrap window closed; route the user to ask an existing admin.
    return false;
  end if;

  insert into public.user_roles (user_id, role, granted_by)
  values (caller_id, 'admin'::public.app_role, caller_id)
  on conflict (user_id, role) do nothing;

  return true;
end;
$$;

drop policy if exists "verified users insert own audit rows" on public.tool_call_audit;
create policy "verified users insert own audit rows" on public.tool_call_audit
  for insert to authenticated
  with check (
    user_id = auth.uid()
    and public.qcompass_email_confirmed()
    and (tenant_id is null or public.is_tenant_member(tenant_id, auth.uid()))
  );

drop policy if exists "verified users create tenants" on public.tenants;
create policy "verified users create tenants" on public.tenants
  for insert to authenticated
  with check (created_by = auth.uid() and public.qcompass_email_confirmed());
