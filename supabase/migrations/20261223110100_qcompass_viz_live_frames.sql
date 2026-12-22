-- P4-05: the frames of runs that are being computed, on their way from the worker
-- to whoever watches. Additive and idempotent (R13); the inverse is
-- down/20261223110100_qcompass_viz_live_frames.down.sql.
--
-- One row per place in a run's timeline: a newer message of a place replaces the
-- older one, so a run never has more rows than its timeline has frames (and two).
-- The rows go when the timeline is baked, when another attempt starts, and an hour
-- after they were written at the latest (JobQueue.store_live).
--
--   * seq: 1, 2, 3, ... over everything one attempt sends. A reader asks for what
--     is after the last one it has seen, and counts what it missed by the gaps.
--   * message: the encoded message of docs/protocol.md, passed on as it is.
--
-- UNLOGGED: nothing here is worth a line in the write-ahead log, and after a crash
-- of the server the table is empty. The run's numbers are in run_results and its
-- timeline in Storage. Written and read by the server only.

create unlogged table if not exists public.viz_live_frames (
  run_id      text not null references public.runs(id) on delete cascade,
  slot        integer not null check (slot between -2 and 4095),
  attempt     integer not null,
  seq         bigint not null check (seq > 0),
  message     bytea not null check (octet_length(message) between 1 and 262144),
  created_at  timestamptz not null default now(),
  primary key (run_id, slot)
);
create index if not exists viz_live_frames_order_idx on public.viz_live_frames(run_id, attempt, seq);
create index if not exists viz_live_frames_created_idx on public.viz_live_frames(created_at);
alter table public.viz_live_frames enable row level security;
revoke all on table public.viz_live_frames from public, anon, authenticated, service_role;
grant select, insert, update, delete on table public.viz_live_frames to service_role;
