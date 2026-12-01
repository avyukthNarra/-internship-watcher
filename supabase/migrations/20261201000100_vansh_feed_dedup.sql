-- Match a shortlink only when both sides have a single possible partner.
-- Exact identities are collapsed first. A closed direct-board copy hides its
-- identity; a closed aggregate copy does not hide another open copy.
create or replace view public.feed_jobs
  with (security_invoker = true)
as
with exact_jobs as (
  select distinct on (j.identity)
         j.id, j.identity, j.company, j.title, j.location, j.url,
         coalesce((select array_agg(distinct t order by t)
                     from public.jobs x cross join lateral unnest(x.terms) as t
                    where x.identity = j.identity), '{}'::text[]) as terms,
         j.source, j.category,
         min(j.first_seen) over (partition by j.identity) as first_seen
    from public.jobs j
   where j.closed_at is null
     and not exists (select 1 from public.jobs c
                      where c.identity = j.identity and c.closed_at is not null
                        and c.source in ('greenhouse', 'lever', 'ashby', 'workday'))
   order by j.identity,
            (j.source in ('greenhouse', 'lever', 'ashby', 'workday')) desc,
            j.first_seen, j.id
), normalized as (
  select e.*,
         regexp_replace(lower(e.company), '[^a-z0-9]+', '', 'g') as company_key,
         regexp_replace(lower(e.title), '[^a-z0-9]+', '', 'g') as title_key,
         regexp_replace(lower(e.location), '[^a-z0-9]+', '', 'g') as location_key,
         array(select distinct regexp_replace(replace(lower(t), 'autumn', 'fall'), '[^a-z0-9]+', '', 'g')
                 from unnest(e.terms) t
                where lower(trim(t)) not in ('', 'n/a', 'na', 'none', 'unknown', 'tbd')) as term_keys,
         (e.source = 'vanshb03' and e.url ~* '^https?://go[.]vansh[.]nyc/') as shortlink
    from exact_jobs e
), candidates as (
  select v.identity as vansh_identity, b.identity as board_identity
    from normalized v join normalized b
      on v.shortlink and not b.shortlink
     and v.company_key <> '' and v.title_key <> '' and v.location_key <> ''
     and v.company_key = b.company_key and v.title_key = b.title_key
     and v.location_key = b.location_key
     and (cardinality(v.term_keys) = 0 or cardinality(b.term_keys) = 0
          or v.term_keys && b.term_keys)
), matches as (
  select vansh_identity, board_identity
    from (select c.*,
                 count(*) over (partition by vansh_identity) as vansh_count,
                 count(*) over (partition by board_identity) as board_count
            from candidates c) counted
   where vansh_count = 1 and board_count = 1
), grouped as (
  select n.*, coalesce(m.board_identity, n.identity) as group_identity
    from normalized n left join matches m on m.vansh_identity = n.identity
)
select distinct on (j.group_identity)
       j.id, j.identity, j.company, j.title, j.location, j.url,
       coalesce((select array_agg(distinct t order by t)
                   from grouped x cross join lateral unnest(x.terms) t
                  where x.group_identity = j.group_identity), '{}'::text[]) as terms,
       j.source, j.category,
       min(j.first_seen) over (partition by j.group_identity) as first_seen
  from grouped j
 order by j.group_identity, j.shortlink,
          (j.source in ('greenhouse', 'lever', 'ashby', 'workday')) desc,
          j.first_seen, j.id;
