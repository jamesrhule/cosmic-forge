-- Wave 2, lane W2-BASE (db1-claim-admin): the first admin is someone the
-- operator named, never whoever asks first. Additive and idempotent (R13);
-- the inverse is down/20261222100000_qcompass_named_first_admin.down.sql.
--
-- claim_admin (20261221100100) gave the admin role to any signed-in user with
-- a confirmed email while no admin existed. On staging the admin seed closes
-- that window, but it refuses an account it did not create
-- (ucgle_f1.db.seed_admin), and a project that is not seeded never closes it:
-- there, whoever signed up and asked first was the admin.
--
-- Now the operator, i.e. the database's owner (the SQL editor, DATABASE_URL),
-- names the address first:
--
--   insert into public.first_admin_nominees (email) values ('ada@example.org');
--
-- and that person claims the role on /login ("First-user admin claim") once
-- they are signed in with that address, confirmed. A claim uses the name up,
-- so an admin who loses the role later does not take it back. Everything else
-- claim_admin asked for still holds: the caller's own confirmed email, and no
-- admin yet. No API role, service_role included, can read or write a name.
-- docs/audit.md is the runbook.
--
-- No name is entered here and existing admins are left alone. The admin seed
-- does not use this table: it grants the role itself, to the account it made.

do $$
begin
  -- A rollback renames a table that holds names; bring it back.
  if to_regclass('public._deprecated_first_admin_nominees_20261222100000') is not null
     and to_regclass('public.first_admin_nominees') is null then
    alter table public._deprecated_first_admin_nominees_20261222100000 rename to first_admin_nominees;
  end if;
end $$;

create table if not exists public.first_admin_nominees (
  -- As Supabase Auth stores addresses: a name in capitals would never match.
  email     text primary key check (email = lower(btrim(email)) and email like '%_@_%'),
  named_at  timestamptz not null default now()
);
alter table public.first_admin_nominees enable row level security;
revoke all on table public.first_admin_nominees from public, anon, authenticated, service_role;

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

  -- Named by the operator, or nothing happens. The claim uses the name up.
  delete from public.first_admin_nominees n where n.email = confirmed_email;
  if not found then
    return false;
  end if;

  insert into public.user_roles (user_id, role, granted_by)
  values (caller_id, 'admin'::public.app_role, caller_id)
  on conflict (user_id, role) do nothing;

  return true;
end;
$$;
