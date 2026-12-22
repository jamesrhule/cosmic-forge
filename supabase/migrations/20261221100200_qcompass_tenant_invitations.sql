-- Gate 1 final review (lane G1-DB, authdb-conscript): nobody becomes a member
-- of a tenant without their consent. Additive and idempotent (R13); the
-- inverse is down/20261221100200_qcompass_tenant_invitations.down.sql.
--
-- Main's "admins manage members" (20260427001133) let any owner or admin
-- insert any user id into public.tenant_members, and every user owns a
-- personal tenant and can read every user id from public.profiles. So anyone
-- could make anyone a member of their tenant: it showed up in the victim's
-- tenant list, and "is a member" decides what they read and file runs under.
--
-- Owners and admins still bring people in, now by invitation:
--   * an owner or admin inserts (tenant_id, user_id, role) into
--     public.tenant_invitations; one pending invitation per user and tenant;
--   * the invited user calls accept_tenant_invitation(<invitation id>), which
--     creates the membership with the role they saw. It takes the invitation's
--     id, so a withdrawn and re-issued invitation with another role is not
--     what an earlier view agreed to;
--   * the invited user declines, or an owner or admin withdraws, by deleting
--     the row. An invitation whose sender is no longer owner or admin of the
--     tenant is not honoured.
-- Owners and admins keep changing members' roles and removing members. They
-- can no longer insert a membership, nor turn one user's into another's:
-- tenant and user of a membership never change, for any writer.
--
-- The service (table owner / service_role: ensure_personal_tenant on signup,
-- AuthStore.add_member, migrations) is not bound by row-level security and
-- still inserts memberships; an API route that adds a member on a user's
-- request must go through an invitation (P4-06).

do $$
begin
  -- A rollback renames the table; bring it (and its rows) back.
  if to_regclass('public._deprecated_tenant_invitations_20261221100200') is not null
     and to_regclass('public.tenant_invitations') is null then
    alter table public._deprecated_tenant_invitations_20261221100200 rename to tenant_invitations;
  end if;
end $$;

create table if not exists public.tenant_invitations (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  user_id     uuid not null references auth.users(id) on delete cascade,
  role        public.tenant_role not null default 'member',
  invited_by  uuid not null default auth.uid() references auth.users(id) on delete cascade,
  created_at  timestamptz not null default now(),
  unique (tenant_id, user_id)
);
create index if not exists tenant_invitations_user_idx on public.tenant_invitations(user_id);
alter table public.tenant_invitations enable row level security;

drop policy if exists "invited users and admins read invitations" on public.tenant_invitations;
create policy "invited users and admins read invitations" on public.tenant_invitations
  for select to authenticated
  using (user_id = auth.uid() or public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));

drop policy if exists "admins invite members" on public.tenant_invitations;
create policy "admins invite members" on public.tenant_invitations
  for insert to authenticated
  with check (invited_by = auth.uid() and public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));

drop policy if exists "invited users decline and admins withdraw" on public.tenant_invitations;
create policy "invited users decline and admins withdraw" on public.tenant_invitations
  for delete to authenticated
  using (user_id = auth.uid() or public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));

create or replace function public.accept_tenant_invitation(_invitation uuid)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  invited public.tenant_invitations;
begin
  delete from public.tenant_invitations
   where id = _invitation and user_id = auth.uid()
  returning * into invited;
  if invited.id is null
     or not coalesce(public.tenant_role(invited.tenant_id, invited.invited_by) in ('owner', 'admin'), false) then
    return false;
  end if;
  insert into public.tenant_members (tenant_id, user_id, role)
  values (invited.tenant_id, invited.user_id, invited.role)
  on conflict (tenant_id, user_id) do nothing;
  return true;
end;
$$;

-- tenant_members: no client insert; role changes and removals as before.
drop policy if exists "admins manage members" on public.tenant_members;
drop policy if exists "admins change member roles" on public.tenant_members;
create policy "admins change member roles" on public.tenant_members
  for update to authenticated
  using (public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'))
  with check (public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));
drop policy if exists "admins remove members" on public.tenant_members;
create policy "admins remove members" on public.tenant_members
  for delete to authenticated
  using (public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));

create or replace function public.qcompass_membership_identity_guard()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  if new.tenant_id is distinct from old.tenant_id or new.user_id is distinct from old.user_id then
    raise exception 'a membership''s tenant and user never change'
      using errcode = 'insufficient_privilege';
  end if;
  return new;
end;
$$;
drop trigger if exists tenant_members_identity_guard on public.tenant_members;
create trigger tenant_members_identity_guard
  before update on public.tenant_members
  for each row execute function public.qcompass_membership_identity_guard();

revoke all on table public.tenant_invitations from public, anon, authenticated, service_role;
grant select, delete on table public.tenant_invitations to authenticated;
grant insert (tenant_id, user_id, role) on table public.tenant_invitations to authenticated;
revoke all on function public.accept_tenant_invitation(uuid) from public, anon, authenticated, service_role;
grant execute on function public.accept_tenant_invitation(uuid) to authenticated;
revoke all on function public.qcompass_membership_identity_guard() from public, anon, authenticated, service_role;
