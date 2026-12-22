-- Wave 2, lane W2-BASE (db1-invite-rejoin): an invitation does not outlive a
-- membership. Additive and idempotent (R13); the inverse is
-- down/20261222100100_qcompass_membership_ends_invitation.down.sql.
--
-- 20261221100200 keeps one pending invitation per user and tenant and deletes
-- it when it is accepted, declined or withdrawn. It could also be pending for
-- someone who already was a member: invited and then added by the service
-- (AuthStore.add_member), or invited while a member. Removing that member
-- left the invitation, and accepting it let them back in, with the invited
-- role. (Accepting it while still a member answered true and changed
-- nothing.)
--
--   * When a membership starts or ends, for any reason and whoever writes,
--     that user's pending invitation to that tenant is deleted. SECURITY
--     DEFINER: an admin who removes themself can no longer see the tenant's
--     invitations, and service_role holds no privilege on the table.
--   * A member cannot be invited. Owners and admins change a member's role on
--     the membership itself ("admins change member roles").
--
-- Someone who was removed can be invited again; that invitation is new.
-- Invitations that exist now are left alone: one for a current member goes
-- when the membership ends.

create or replace function public.qcompass_membership_ends_invitation()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  m public.tenant_members := case when tg_op = 'DELETE' then old else new end;
begin
  delete from public.tenant_invitations i where i.tenant_id = m.tenant_id and i.user_id = m.user_id;
  return null;
end;
$$;
revoke all on function public.qcompass_membership_ends_invitation() from public, anon, authenticated, service_role;

drop trigger if exists tenant_members_end_invitation on public.tenant_members;
create trigger tenant_members_end_invitation
  after insert or delete on public.tenant_members
  for each row execute function public.qcompass_membership_ends_invitation();

drop policy if exists "admins invite members" on public.tenant_invitations;
create policy "admins invite members" on public.tenant_invitations
  for insert to authenticated
  with check (
    invited_by = auth.uid()
    and public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin')
    and not public.is_tenant_member(tenant_id, user_id)
  );
