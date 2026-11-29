-- Workday results fetched by Sai's laptop (GitHub runners are blocked by Workday's Cloudflare).
-- One row; pipeline.py reads it when config.json sets "workday_source": "laptop".
create table public.workday_results (
  id         smallint primary key default 1 check (id = 1),
  fetched_at timestamptz not null,
  data       jsonb not null check (pg_column_size(data) <= 5 * 1024 * 1024),
  updated_at timestamptz not null default now()
);

alter table public.workday_results enable row level security;
revoke all on public.workday_results from public, anon, authenticated;

-- Restricted login for the laptop: it can read and write this one table and nothing else.
-- No password here: set it out of band with `alter role workday_laptop password '...'`.
do $$
begin
  if not exists (select from pg_roles where rolname = 'workday_laptop') then
    create role workday_laptop login nobypassrls nocreatedb nocreaterole noinherit;
  end if;
end $$;

grant usage on schema public to workday_laptop;
grant select, insert, update on public.workday_results to workday_laptop;
create policy "laptop maintains workday results" on public.workday_results
  for all to workday_laptop using (id = 1) with check (id = 1);
