-- Inverse of 20261222100000_qcompass_named_first_admin.sql: claim_admin of
-- 20261221100100, which gives the role to any confirmed user who asks while
-- no admin exists. Make sure there is an admin before rolling this back.
-- R13: a table that holds names is renamed, never dropped, and re-applying
-- the up migration brings it back; an empty one goes.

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

do $$
begin
  if to_regclass('public.first_admin_nominees') is null then
    return;
  end if;
  if exists (select 1 from public.first_admin_nominees) then
    alter table public.first_admin_nominees rename to _deprecated_first_admin_nominees_20261222100000;
  else
    drop table public.first_admin_nominees;
  end if;
end $$;
