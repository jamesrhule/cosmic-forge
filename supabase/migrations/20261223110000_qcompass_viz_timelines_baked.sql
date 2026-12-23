-- P4-04: timelines the worker baked from a run's own numbers. Additive and
-- idempotent (R13); the inverse is
-- down/20261223110000_qcompass_viz_timelines_baked.down.sql.
--
-- public.viz_timelines stays what it was: rows a browser writes for its own
-- runs. A row there proves nothing about the engine (critic-forged-timeline),
-- so what the engine baked is in a table of its own that no client can read or
-- write. The object is in the viz-timelines bucket, as
-- '<run_id>/timeline-<job>-<attempt>.zarr.zip'.
--
--   * sha256, bytes_size: the object's. The API refuses one that differs.
--   * read_token: Storage's signed read of exactly this object. The worker, which
--     has the service-role key, asks for it; the API reads the object with it and
--     needs no key of its own (SEC-L5). It is a credential: service only.
--   * source_path: the HDF5 file in run-artifacts it was baked from.

do $$
begin
  -- A rollback renames a table that holds rows; bring it back.
  if to_regclass('public._deprecated_baked_timelines_20261223110000') is not null
     and to_regclass('public.baked_timelines') is null then
    alter table public._deprecated_baked_timelines_20261223110000 rename to baked_timelines;
  end if;
end $$;

create table if not exists public.baked_timelines (
  run_id        text primary key references public.runs(id) on delete cascade,
  tenant_id     uuid not null references public.tenants(id) on delete cascade,
  storage_path  text not null,
  read_token    text,
  source_path   text not null,
  bytes_size    bigint not null check (bytes_size > 0),
  sha256        text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  frame_count   integer not null check (frame_count > 0),
  manifest      jsonb not null,
  baked_at      timestamptz not null default now()
);
create index if not exists baked_timelines_tenant_idx on public.baked_timelines(tenant_id);
alter table public.baked_timelines enable row level security;
revoke all on table public.baked_timelines from public, anon, authenticated, service_role;
grant select, insert, update on table public.baked_timelines to service_role;
