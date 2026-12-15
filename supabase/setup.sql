-- One RAISE project per Supabase project. Run in the Supabase SQL editor.
begin;
create table if not exists public.abh_members (
  user_id uuid primary key references auth.users(id) on delete cascade
);
create table if not exists public.abh_schedules (
  owner_id uuid not null default auth.uid() references public.abh_members(user_id) on delete cascade,
  portal text not null check (portal in ('admin','technical')),
  device uuid not null,
  revision uuid not null default gen_random_uuid(),
  entries jsonb not null check (jsonb_typeof(entries)='array' and jsonb_array_length(entries)<=10000 and octet_length(entries::text)<=4000000),
  primary key (owner_id, portal)
);
alter table public.abh_members enable row level security;
alter table public.abh_schedules enable row level security;
revoke all on public.abh_members, public.abh_schedules from public, anon, authenticated;
grant select on public.abh_members, public.abh_schedules to authenticated;
grant insert (portal,device,entries), update (entries,revision), delete on public.abh_schedules to authenticated;

drop policy if exists own_membership on public.abh_members;
create policy own_membership on public.abh_members for select to authenticated
  using (user_id = (select auth.uid()));
drop policy if exists team_read on public.abh_schedules;
create policy team_read on public.abh_schedules for select to authenticated
  using (exists (select 1 from public.abh_members where user_id = (select auth.uid())));
drop policy if exists own_publish on public.abh_schedules;
create policy own_publish on public.abh_schedules for insert to authenticated
  with check (owner_id = (select auth.uid()));
drop policy if exists own_update on public.abh_schedules;
create policy own_update on public.abh_schedules for update to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
drop policy if exists own_remove on public.abh_schedules;
create policy own_remove on public.abh_schedules for delete to authenticated
  using (owner_id = (select auth.uid()));
commit;
