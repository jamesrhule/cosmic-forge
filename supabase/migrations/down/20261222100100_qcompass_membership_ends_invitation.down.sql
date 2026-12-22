-- Inverse of 20261222100100_qcompass_membership_ends_invitation.sql: no
-- clean-up when a membership starts or ends, and 20261221100200's policy,
-- which also let owners and admins invite someone who already is a member.
-- Neither object holds data.

drop trigger if exists tenant_members_end_invitation on public.tenant_members;
drop function if exists public.qcompass_membership_ends_invitation();

drop policy if exists "admins invite members" on public.tenant_invitations;
create policy "admins invite members" on public.tenant_invitations
  for insert to authenticated
  with check (invited_by = auth.uid() and public.tenant_role(tenant_id, auth.uid()) in ('owner', 'admin'));
