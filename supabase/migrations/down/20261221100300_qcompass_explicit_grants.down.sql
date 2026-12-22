-- Inverse of 20261221100300_qcompass_explicit_grants.sql: the privileges that
-- PUBLIC, anon, authenticated and service_role held on public's tables,
-- sequences and functions before it, from the rows it recorded; whatever it
-- granted beyond them is revoked. An object that is gone is skipped. The
-- record (grants only, no user data) is dropped.
do $$
declare
  g record;
begin
  if to_regclass('public._qcompass_grants_before_20261221100300') is null then
    raise exception 'public._qcompass_grants_before_20261221100300 is missing: nothing to restore from';
  end if;
  for g in
    select case c.relkind when 'S' then 'sequence' else 'table' end as kind, format('public.%I', c.relname) as object
      from pg_class c
     where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p', 'v', 'm', 'f', 'S')
       and pg_get_userbyid(c.relowner) = current_user
    union all
    select 'function', format('public.%I(%s)', p.proname, pg_get_function_identity_arguments(p.oid))
      from pg_proc p
     where p.pronamespace = 'public'::regnamespace and pg_get_userbyid(p.proowner) = current_user
  loop
    execute format('revoke all on %s %s from public, anon, authenticated, service_role', g.kind, g.object);
  end loop;
  for g in
    select b.* from public._qcompass_grants_before_20261221100300 b
     where case when b.kind = 'function'
                then exists (select 1 from pg_proc p where p.pronamespace = 'public'::regnamespace
                              and format('public.%I(%s)', p.proname, pg_get_function_identity_arguments(p.oid)) = b.object)
                else to_regclass(b.object) is not null end
  loop
    execute format('grant %s %s on %s %s to %s', g.privilege, g.columns, g.kind, g.object, g.grantee);
  end loop;
end $$;
drop table public._qcompass_grants_before_20261221100300;
