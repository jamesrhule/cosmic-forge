-- Inverse of 20261221100200_qcompass_tenant_invitations.sql: main's "admins
-- manage members" policy (20260427001133). R13: tenant_invitations holds user
-- data and is renamed (deprecated), never dropped, with its policies removed
-- so nobody reads it; re-applying the up migration brings it back. The
-- functions and the trigger hold no data and are dropped.

drop trigger if exists tenant_members_identity_guard on public.tenant_members;
drop function if exists public.qcompass_membership_identity_guard();

drop policy if exists "admins change member roles" on public.tenant_members;
drop policy if exists "admins remove members" on public.tenant_members;
drop policy if exists "admins manage members" on public.tenant_members;
create policy "admins manage members" on public.tenant_members
  for all to authenticated
  using (public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'))
  with check (public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));

drop function if exists public.accept_tenant_invitation(uuid);
do $$
begin
  if to_regclass('public.tenant_invitations') is not null then
    drop policy if exists "invited users and admins read invitations" on public.tenant_invitations;
    drop policy if exists "admins invite members" on public.tenant_invitations;
    drop policy if exists "invited users decline and admins withdraw" on public.tenant_invitations;
    revoke all on table public.tenant_invitations from authenticated;
    alter table public.tenant_invitations rename to _deprecated_tenant_invitations_20261221100200;
  end if;
end $$;
