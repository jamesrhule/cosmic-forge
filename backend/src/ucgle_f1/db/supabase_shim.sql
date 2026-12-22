-- Supabase-compatibility shim for a plain Postgres (P3-01 test harness).
--
-- Applied ONLY by ucgle_f1.db.migrate when the target database has no
-- `auth` schema (a local cluster or CI's postgres:16 service). A real
-- Supabase project already has all of this; the shim is never applied there.
-- It provides the objects the migrations reference: the API roles, the
-- auth schema with uid()/role()/jwt() read from request claims (the
-- PostgREST convention), and minimal storage and cron schemas.

do $$ begin create role anon nologin; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
do $$ begin create role service_role nologin bypassrls; exception when duplicate_object then null; end $$;

create schema if not exists auth;
create schema if not exists storage;
create schema if not exists extensions;
create schema if not exists cron;
grant usage on schema auth, storage, extensions, public to anon, authenticated, service_role;

create table if not exists auth.users (
  id uuid primary key default gen_random_uuid(),
  email text,
  raw_user_meta_data jsonb not null default '{}'::jsonb,
  raw_app_meta_data jsonb not null default '{}'::jsonb,
  email_confirmed_at timestamptz,
  created_at timestamptz not null default now()
);

create or replace function auth.jwt() returns jsonb
language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;

create or replace function auth.uid() returns uuid
language sql stable as $$
  select nullif(coalesce(current_setting('request.jwt.claim.sub', true), auth.jwt() ->> 'sub'), '')::uuid
$$;

create or replace function auth.role() returns text
language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), auth.jwt() ->> 'role')
$$;

create table if not exists storage.buckets (
  id text primary key,
  name text not null,
  public boolean not null default false,
  created_at timestamptz not null default now()
);
create table if not exists storage.objects (
  id uuid primary key default gen_random_uuid(),
  bucket_id text references storage.buckets(id),
  name text,
  owner uuid,
  metadata jsonb,
  created_at timestamptz not null default now()
);
alter table storage.objects enable row level security;
-- Supabase grants the API roles the table privileges on storage.objects and
-- leaves access to RLS. Without these grants every storage policy would fail
-- with "permission denied" whatever it says, and a storage RLS test would
-- pass vacuously (Gate 1 round 2, c2). Buckets are only read here (the shim
-- enables no RLS on storage.buckets, so it grants no writes).
grant select, insert, update, delete on storage.objects to anon, authenticated, service_role;
grant select on storage.buckets to anon, authenticated, service_role;
create or replace function storage.foldername(name text) returns text[]
language sql immutable as $$ select string_to_array(name, '/') $$;

create table if not exists cron.job (
  jobid bigserial primary key,
  jobname text unique,
  schedule text not null,
  command text not null
);
create or replace function cron.schedule(job_name text, schedule text, command text) returns bigint
language sql as $$
  insert into cron.job (jobname, schedule, command) values (job_name, schedule, command)
  on conflict (jobname) do update set schedule = excluded.schedule, command = excluded.command
  returning jobid
$$;
create or replace function cron.unschedule(job_id bigint) returns boolean
language sql as $$ delete from cron.job where jobid = job_id returning true $$;

-- Default privileges on new public objects: those of a NEW Supabase project,
-- which is what the product database is (LEDGER Decision 20). Until
-- 2026-05-30 Supabase granted anon, authenticated and service_role everything
-- on every new table, sequence and function; a new project grants them nothing
-- the Data API uses, so a migration that relies on the old default passes
-- against the old shim and fails with 42501 on the real project (Gate 1,
-- db-grants). What a new project still hands out (Supabase docs, "Securing
-- your API", section "Default privileges"): TRUNCATE, REFERENCES, TRIGGER and,
-- on Postgres 17, MAINTAIN on tables; UPDATE on sequences; and EXECUTE on
-- functions, through Postgres' own global default for PUBLIC. The migrations
-- revoke those and grant what each role needs, per object
-- (20261221100300_qcompass_explicit_grants.sql); backend/tests/
-- test_db_privileges.py asserts the result for every object.
do $$
begin
  alter default privileges in schema public
    grant truncate, references, trigger on tables to anon, authenticated, service_role;
  if current_setting('server_version_num')::int >= 170000 then
    execute 'alter default privileges in schema public grant maintain on tables to anon, authenticated, service_role';
  end if;
  alter default privileges in schema public
    grant update on sequences to anon, authenticated, service_role;
end $$;
