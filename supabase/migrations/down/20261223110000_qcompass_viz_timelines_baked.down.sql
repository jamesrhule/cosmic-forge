-- Inverse of 20261223110000_qcompass_viz_timelines_baked.sql. The timelines can
-- be baked again from run-artifacts, but R13 still holds: a table with rows is
-- renamed, and re-applying the up migration brings it back; an empty one goes.

do $$
begin
  if to_regclass('public.baked_timelines') is null then
    return;
  end if;
  if exists (select 1 from public.baked_timelines) then
    alter table public.baked_timelines rename to _deprecated_baked_timelines_20261223110000;
  else
    drop table public.baked_timelines;
  end if;
end $$;
