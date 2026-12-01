-- Match a shortlink only when both sides have a single possible partner.
-- Form exact identities and unambiguous shortlink groups before applying
-- visibility, so a closed direct-board copy hides its entire matched group.
create or replace view public.feed_jobs
  with (security_invoker = true)
as
with exact_jobs as (
  select distinct on (j.identity)
         j.id, j.identity, j.company, j.title, j.location, j.url,
         coalesce((select array_agg(distinct t order by t)
                     from public.jobs x cross join lateral unnest(x.terms) as t
                    where x.identity = j.identity), '{}'::text[]) as terms,
         j.source, j.category, j.closed_at,
         bool_or(j.closed_at is null) over (partition by j.identity) as has_open,
         bool_or(j.closed_at is not null and
                 j.source in ('greenhouse', 'lever', 'ashby', 'workday'))
           over (partition by j.identity) as has_closed_board,
         min(j.first_seen) over (partition by j.identity) as first_seen
    from public.jobs j
   order by j.identity,
            (j.closed_at is null) desc,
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
), visibility as (
  select group_identity, bool_or(has_open) as has_open,
         bool_or(has_closed_board) as has_closed_board
    from grouped group by group_identity
)
select distinct on (j.group_identity)
       j.id, j.identity, j.company, j.title, j.location, j.url,
       coalesce((select array_agg(distinct t order by t)
                   from grouped x cross join lateral unnest(x.terms) t
                  where x.group_identity = j.group_identity), '{}'::text[]) as terms,
       j.source, j.category,
       (select min(x.first_seen) from grouped x
         where x.group_identity = j.group_identity) as first_seen
  from grouped j join visibility v on v.group_identity = j.group_identity
 where v.has_open and not v.has_closed_board and j.closed_at is null
 order by j.group_identity, j.shortlink,
          (j.source in ('greenhouse', 'lever', 'ashby', 'workday')) desc,
          j.first_seen, j.id;
