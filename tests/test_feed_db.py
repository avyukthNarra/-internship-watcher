"""The website feed must show each job once and hide closed jobs.

These run the real migrations on Postgres (the CI `db` job) and query the feed
the relation used by the public snapshot loader and the top_jobs function
as the anon role. The website filters the public snapshot in memory.
"""
from contextlib import redirect_stderr
from io import StringIO
import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import psycopg

import db
import pipeline
import watcher
import workday_results
from job_utils import job_identity

TEST_URL = os.environ.get("TEST_DATABASE_URL")
ROOT = Path(__file__).resolve().parents[1]
BOARD_URL = "https://boards.greenhouse.io/acme/jobs/123"


def main_feed_relation():
    """Locate the public listing query without confusing it with the company query."""
    source = ROOT / "site/src/lib/public-feed.ts"
    feed = source.read_text(encoding="utf-8")
    match = re.search(r'\.from\("([a-z_]+)"\)\.select\(JOB_COLUMNS\b', feed)
    if not match:
        raise AssertionError(f"could not find the public feed query in {source.name}")
    return match.group(1)


@unittest.skipUnless(TEST_URL, "set TEST_DATABASE_URL to run Postgres tests")
class FeedDedupDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_URL": TEST_URL})
        self.env.start()
        self.addCleanup(self.env.stop)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("drop schema if exists public cascade")
            conn.execute("create schema public")
            conn.execute("drop schema if exists auth cascade")
            for role in ("anon", "authenticated", "service_role"):
                conn.execute(f"drop role if exists {role}")
            conn.execute((ROOT / "supabase/tests/local_auth_stub.sql").read_text())
            for migration in sorted((ROOT / "supabase/migrations").glob("*.sql")):
                conn.execute(migration.read_text())
            conn.execute("insert into public.default_top_companies (name) values ('Acme')")

        now = datetime.now(timezone.utc)
        self.feed_seen = now - timedelta(days=2)
        self.board_seen = now - timedelta(days=1)
        base = {"company": "Acme", "title": "SWE Intern", "location": "Remote",
                "terms": ["Summer 2027"], "category": "Software"}
        # The aggregate feed lists the posting first; the direct board picks it up a day later.
        self.feed_copy = {**base, "id": "simplify:abc", "source": "simplify",
                          "url": BOARD_URL + "?utm_source=Simplify&ref=Simplify"}
        # Direct boards carry no season terms; only the aggregate feed knows "Summer 2027".
        self.board_copy = {**base, "id": "greenhouse:acme:123", "url": BOARD_URL, "terms": []}
        other = {**base, "id": "greenhouse:acme:789", "title": "Data Intern",
                 "url": "https://boards.greenhouse.io/acme/jobs/789"}
        closed = {**base, "id": "greenhouse:acme:456", "title": "Closed Intern",
                  "url": "https://boards.greenhouse.io/acme/jobs/456"}
        self.assertEqual(job_identity(self.feed_copy), job_identity(self.board_copy))
        db.upsert_jobs([self.feed_copy], self.feed_seen)
        db.upsert_jobs([self.board_copy, other, closed], self.board_seen)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (closed["id"],))

    def anon_rows(self, query, params=()):
        db.refresh_feed_snapshot()
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("set role anon")
            return conn.execute(query, params).fetchall()

    def test_active_old_job_uses_last_seen_and_preserves_first_seen(self):
        old = self.feed_seen - timedelta(days=46)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set first_seen = %s, last_seen = %s where id = %s", (old, self.board_seen, self.board_copy["id"]))
        rows = self.anon_rows("select first_seen, last_seen from public.feed_jobs where id = %s and last_seen >= now() - interval '45 days'", (self.board_copy["id"],))
        self.assertEqual(rows, [(old, self.board_seen)])

    def test_health_counts_visible_groups_with_recent_activity(self):
        old = self.feed_seen - timedelta(days=46)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set first_seen = %s where identity = %s",
                         (old, job_identity(self.board_copy)))
        db.refresh_feed_snapshot()
        self.assertEqual(db.read_data_summary(datetime.now(timezone.utc))["open_jobs"], 2)

    def test_feed_presence_refreshes_only_eligible_open_rows(self):
        old = self.feed_seen - timedelta(days=46)
        ids = ('present', 'excluded', 'missing', 'recent', 'closed')
        jobs = [{**self.feed_copy, 'id': f'jobright:{name}', 'source': 'jobright'} for name in ids]
        db.upsert_jobs(jobs, old)
        with db.connect() as conn:
            conn.execute("update public.jobs set last_seen = %s where id = 'jobright:recent'", (self.feed_seen - timedelta(minutes=30),))
            conn.execute("update public.jobs set closed_at = %s where id = 'jobright:closed'", (old,))
        db.close_missing_feed_jobs({'jobright': {'jobright:present', 'jobright:excluded', 'jobright:recent', 'jobright:closed'}},
                                   self.feed_seen, title_excluded_ids={'jobright': {'jobright:excluded'}})
        with db.connect() as conn:
            rows = dict(conn.execute("select id, last_seen from public.jobs where source = 'jobright'"))
        self.assertEqual(rows['jobright:present'], self.feed_seen)
        self.assertEqual(rows['jobright:recent'], self.feed_seen - timedelta(minutes=30))
        for name in ('excluded', 'missing', 'closed'):
            self.assertEqual(rows[f'jobright:{name}'], old)

    def test_failed_replacement_rolls_back_feed_closure_and_checkpoint(self):
        old = {**self.feed_copy, "id": "jobright:old", "source": "jobright", "url": "https://jobs.example/old"}
        replacement = {**old, "id": "jobright:replacement", "url": "https://jobs.example/new"}
        present = {"jobright": {replacement["id"]}}
        db.upsert_jobs([old], self.feed_seen)
        db.close_missing_feed_jobs(present, self.feed_seen, jobright_missing_grace_days=1)
        db.refresh_feed_snapshot()
        with db.connect() as conn:
            checkpoint = conn.execute("""select value, updated_at from public.state_docs
                                         where name = 'missing-feed:jobright'""").fetchone()
            self.assertEqual(checkpoint[0]["missing"], {old["id"]: self.feed_seen.timestamp()})
            conn.execute("""alter table public.jobs add constraint reject_replacement
                            check (id <> 'jobright:replacement')""")

        scan = watcher.DiscoveredJobs([replacement], {}, feed_present_ids=present)
        with patch.object(pipeline.CONFIG_PATH.__class__, "read_text",
                          return_value='{"companies":[],"jobright":{"missing_grace_days":1}}'), \
             patch.object(watcher, "validate_config"), patch.object(watcher, "discover", return_value=scan), \
             patch.dict(watcher.SOURCE_HEALTH, {}, clear=True), \
             patch.object(pipeline.time, "time", return_value=self.board_seen.timestamp() + 1), \
             patch.object(db, "refresh_feed_snapshot", wraps=db.refresh_feed_snapshot) as refresh, \
             redirect_stderr(StringIO()) as stderr:
            self.assertEqual(pipeline.main(), 1)
        self.assertIn("reject_replacement", stderr.getvalue())
        refresh.assert_called_once_with()

        with db.connect() as conn:
            self.assertEqual(conn.execute("select id, closed_at from public.jobs where source = 'jobright'").fetchall(),
                             [(old["id"], None)])
            self.assertEqual(conn.execute("""select value, updated_at from public.state_docs
                                             where name = 'missing-feed:jobright'""").fetchone(), checkpoint)
            self.assertEqual(conn.execute("select id from public.feed_jobs where source = 'jobright'").fetchall(),
                             [(old["id"],)])

    def test_jobright_closure_sql_error_preserves_upserts(self):
        job = {**self.feed_copy, 'id': 'jobright:new', 'source': 'jobright'}
        scan = watcher.DiscoveredJobs([job], {}, feed_present_ids={'jobright': {job['id']}})
        scan.jobright_checks = {'jobright:old': 'removed'}
        scan.workday_checked_at = datetime.now(timezone.utc)

        def fail_in_sql(*args, conn, **kwargs):
            conn.execute('select 1 / 0')

        with patch.object(pipeline.CONFIG_PATH.__class__, 'read_text', return_value='{"companies":[]}'), \
             patch.object(watcher, 'validate_config'), patch.object(watcher, 'discover', return_value=scan), \
             patch.dict(watcher.SOURCE_HEALTH, {}, clear=True), \
             patch.object(db, 'close_confirmed_jobright_jobs', side_effect=fail_in_sql), \
             redirect_stderr(StringIO()):
            self.assertEqual(pipeline.main(), 0)
        with db.connect() as conn:
            self.assertEqual(conn.execute('select id from public.jobs where id = %s', (job['id'],)).fetchone(),
                             (job['id'],))

    def test_jobright_handoff_closes_only_removed_without_newer_sightings(self):
        removed, live, unknown, present, newer = [f'jobright:{i}' for i in range(5)]
        ids = [removed, live, unknown, present, newer]
        db.upsert_jobs([{**self.feed_copy, 'id': job_id, 'source': 'jobright'} for job_id in ids],
                       self.feed_seen)
        checked_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        missing_since = (checked_at - timedelta(days=1)).timestamp()
        with db.connect() as conn:
            conn.execute('update public.jobs set last_seen = now() where id = %s', (newer,))
            conn.execute("""insert into public.state_docs (name, kind, value)
                            values ('missing-feed:jobright', 'value', %s)""",
                         (db.Jsonb({'missing': dict.fromkeys(ids, missing_since)}),))
        config = '{"companies":[],"workday_source":"laptop","jobright":{"enabled":true,"repos":["Test"]},"simplify":{"enabled":false}}'
        data = {'schema': 1, 'fetched_at': checked_at.isoformat(), 'boards': {},
                'jobright_checks': {removed: 'removed', live: 'live', unknown: 'unknown',
                                    present: 'removed', newer: 'removed'}}

        def feed(cfg):
            watcher.SOURCE_HEALTH['https://raw.githubusercontent.com/jobright-ai/Test/master/README.md'] = {'ok': complete}
            return watcher.FeedJobs(present_ids={present} if complete else None)

        self.addCleanup(setattr, watcher, 'WORKDAY_RESULTS_LOADER', watcher.WORKDAY_RESULTS_LOADER)
        with patch.object(pipeline.CONFIG_PATH.__class__, 'read_text', return_value=config), \
             patch.dict(watcher.SOURCE_HEALTH, {}, clear=True), \
             patch.object(watcher, 'fetch_jobright', side_effect=feed), \
             patch.object(db, 'close_confirmed_jobright_jobs', wraps=db.close_confirmed_jobright_jobs) as close, \
             patch.object(workday_results, 'read_results_db',
                          side_effect=lambda url, boards: workday_results.check_fresh(data, boards)):
            complete = False
            self.assertEqual(pipeline.main(), 0)
            close.assert_not_called()
            with db.connect() as conn:
                self.assertEqual(dict(conn.execute("select id, closed_at from public.jobs where source = 'jobright'")),
                                 dict.fromkeys(ids))
            complete = True
            self.assertEqual(pipeline.main(), 0)
            self.assertEqual(close.call_args.args[3], checked_at)
        with db.connect() as conn:
            rows = dict(conn.execute("select id, closed_at from public.jobs where source = 'jobright'"))
            checkpoint, = conn.execute("""select value from public.state_docs
                                          where name = 'missing-feed:jobright'""").fetchone()
        self.assertIsNotNone(rows.pop(removed))
        self.assertEqual(rows, dict.fromkeys([live, unknown, present, newer]))
        self.assertNotIn(present, checkpoint['missing'])

    def test_jobright_detail_closure_requires_a_day_old_checkpoint_entry(self):
        absent, recent, qualifying = 'jobright:ab', 'jobright:bc', 'jobright:cd'
        ids = [absent, recent, qualifying]
        db.upsert_jobs([{**self.feed_copy, 'id': job_id, 'source': 'jobright'} for job_id in ids],
                       self.feed_seen)
        now = datetime.now(timezone.utc)
        with db.connect() as conn:
            conn.execute("""insert into public.state_docs (name, kind, value)
                            values ('missing-feed:jobright', 'value', %s)""",
                         (db.Jsonb({'missing': {
                             recent: (now - timedelta(hours=23)).timestamp(),
                             qualifying: (now - timedelta(hours=24)).timestamp(),
                         }}),))
            db.close_confirmed_jobright_jobs(dict.fromkeys(ids, 'removed'), set(), now,
                                             now - timedelta(minutes=10), conn=conn)
            rows = dict(conn.execute("select id, closed_at from public.jobs where source = 'jobright'"))
        self.assertEqual(rows, {absent: None, recent: None, qualifying: now})

    def test_expired_board_does_not_match_shortlink(self):
        for closed in (False, True):
            with self.subTest(closed=closed):
                with psycopg.connect(TEST_URL, autocommit=True) as conn:
                    conn.execute("delete from public.jobs where id = %s", (self.feed_copy["id"],))
                    conn.execute("update public.jobs set first_seen = %s, last_seen = %s, closed_at = %s where id = %s", (self.feed_seen - timedelta(days=60), self.feed_seen - timedelta(days=45), self.feed_seen - timedelta(days=40) if closed else None, self.board_copy["id"]))
                vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03", "url": "https://go.vansh.nyc/1Im"}
                db.upsert_jobs([vansh], self.feed_seen)
                rows = self.anon_rows("select id, first_seen, member_identities from public.feed_jobs where title = 'SWE Intern'")
                short = next(row for row in rows if row[0] == vansh["id"])
                self.assertEqual(short[1:], (self.feed_seen, [job_identity(vansh)]))
                self.assertEqual(len(rows), 1 if closed else 2)

    def test_fuzzy_last_seen_ignores_closed_copies(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03", "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([vansh], self.board_seen + timedelta(hours=1))
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now(), last_seen = now() where id = %s", (self.feed_copy["id"],))
        rows = self.anon_rows("select last_seen from public.feed_jobs where id = %s", (self.board_copy["id"],))
        self.assertEqual(rows, [(self.board_seen + timedelta(hours=1),)])

    def test_expired_candidate_does_not_make_live_match_ambiguous(self):
        expired = {**self.board_copy, "id": "greenhouse:acme:124", "url": "https://boards.greenhouse.io/acme/jobs/124"}
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03", "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([expired], self.feed_seen - timedelta(days=45))
        db.upsert_jobs([vansh], self.feed_seen)
        rows = self.anon_rows("select id, member_identities from public.feed_jobs where title = 'SWE Intern'")
        board = next(row for row in rows if row[0] == self.board_copy["id"])
        self.assertIn(job_identity(vansh), board[1])
        self.assertEqual(len(rows), 2)

    def test_matched_members_include_shortlink(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03", "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([vansh], self.feed_seen)
        rows = self.anon_rows("select identity, member_identities from public.feed_jobs where id = %s", (self.board_copy["id"],))
        self.assertEqual(set(rows[0][1]), {job_identity(vansh), job_identity(self.board_copy)})

    def test_feed_plan_has_no_per_row_job_or_cte_aggregate_subplans(self):
        # No timing threshold: CI hardware varies. A correlated scan over jobs
        # or a materialized CTE repeats work for every output row (quadratic).
        # The small per-row unnest of season terms is intentionally allowed.
        plan = self.anon_rows(
            "explain (format json) select * from public.feed_jobs "
            "order by first_seen desc limit 50")[0][0][0]["Plan"]

        def nodes(node):
            yield node
            for child in node.get("Plans", []):
                yield from nodes(child)

        rescans = [node for node in nodes(plan)
                   if node.get("Parent Relationship") == "SubPlan"
                   and any(child.get("Node Type") == "CTE Scan"
                           or child.get("Relation Name") == "jobs"
                           for child in nodes(node))]
        self.assertEqual(rescans, [], "aggregate job/CTE data once, not per output row")

    def test_tracker_history_survives_switch_to_direct_board(self):
        viewer = "00000000-0000-0000-0000-00000000000a"
        other = "00000000-0000-0000-0000-00000000000b"
        original = self.feed_copy["id"]
        db.refresh_feed_snapshot()
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("insert into auth.users (id, email) values (%s, 'a@example.test'), (%s, 'b@example.test')",
                         (viewer, other))
            conn.execute("insert into public.user_jobs (user_id, job_id, notes) values (%s, %s, 'follow up'), (%s, %s, 'private')",
                         (viewer, original, other, self.board_copy["id"]))
            conn.execute("set role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (viewer,))
            matches = conn.execute("""
                select f.id, u.job_id from public.feed_jobs f
                join public.jobs j on j.identity = f.identity
                join public.user_jobs u on u.job_id = j.id
                where f.id = %s
            """, (self.board_copy["id"],)).fetchall()
            self.assertEqual(matches, [(self.board_copy["id"], original)])
            conn.execute("update public.user_jobs set status = 'applied' where job_id = %s and status = 'saved'",
                         (matches[0][1],))
            self.assertEqual(conn.execute("select job_id, status, notes from public.user_jobs").fetchall(),
                             [(original, "applied", "follow up")])
            events = conn.execute("select status from public.user_job_events where job_id = %s order by id",
                                  (original,)).fetchall()
            self.assertEqual(events, [("saved",), ("applied",)])

    def test_main_feed_shows_each_job_once_and_hides_closed(self):
        relation = main_feed_relation()
        rows = self.anon_rows(
            f"select id, first_seen from public.{relation} "
            "where first_seen >= now() - interval '45 days' order by first_seen desc, id")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])
        # The direct board row is shown (canonical apply link), dated when the job was first seen anywhere.
        first_seen = dict(rows)["greenhouse:acme:123"]
        self.assertEqual(first_seen, self.feed_seen)

    def test_top_feed_shows_each_job_once_and_hides_closed(self):
        rows = self.anon_rows("select id, total_count from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])
        self.assertEqual({r[1] for r in rows}, {2})

    def test_shown_row_keeps_terms_from_every_copy(self):
        relation = main_feed_relation()
        rows = self.anon_rows(
            f"select id from public.{relation} where terms @> array['Summer 2027']::text[] order by id")
        self.assertEqual([r[0] for r in rows], ["greenhouse:acme:123", "greenhouse:acme:789"])
        rows = self.anon_rows(
            "select id, terms from public.top_jobs(45, 24, 0, null, 'Summer 2027', null, null) order by id")
        self.assertEqual(rows, [("greenhouse:acme:123", ["Summer 2027"]), ("greenhouse:acme:789", ["Summer 2027"])])

    def test_closed_feed_copy_does_not_hide_open_board_copy(self):
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.feed_copy["id"],))
        relation = main_feed_relation()
        rows = self.anon_rows(f"select id, first_seen from public.{relation}")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])
        self.assertEqual(dict(rows)[self.board_copy["id"]], self.feed_seen)
        rows = self.anon_rows("select id, first_seen from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertEqual(dict(rows)[self.board_copy["id"]], self.feed_seen)
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])

    def test_resolved_shortlink_uses_exact_identity_despite_different_metadata(self):
        from shortlinks import resolve_jobs
        from unittest.mock import Mock
        vansh = {**self.feed_copy, "id": "vanshb03:resolved", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im", "title": "Software Engineering Intern, AI",
                 "location": "Remote, USA", "terms": ["Fall 2027"]}
        db.upsert_jobs([vansh], self.feed_seen - timedelta(days=1))
        original = {vansh["id"]: vansh["url"]}
        with patch("shortlinks.requests.head", return_value=Mock(status_code=302, headers={"Location": BOARD_URL})), \
             patch("net_safety.is_public_url", return_value=True):
            resolve_jobs([vansh], {})
        db.update_resolved_job_urls([vansh], original)
        rows = self.anon_rows(f"select id, terms, first_seen from public.{main_feed_relation()} where identity = 'greenhouse:123'")
        self.assertEqual(rows, [(self.board_copy["id"], ["Fall 2027", "Summer 2027"], self.feed_seen - timedelta(days=1))])
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.board_copy["id"],))
        self.assertEqual(self.anon_rows(f"select id from public.{main_feed_relation()} where identity = 'greenhouse:123'"), [])

    def test_vansh_shortlink_merges_with_board_and_preserves_terms(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im", "terms": ["Fall 2027", "Summer 2027"]}
        db.upsert_jobs([vansh], self.feed_seen - timedelta(days=1))
        relation = main_feed_relation()
        rows = self.anon_rows(f"select id, url, terms, first_seen from public.{relation} where title = 'SWE Intern'")
        self.assertEqual(rows, [(self.board_copy["id"], BOARD_URL,
                                 ["Fall 2027", "Summer 2027"], self.feed_seen - timedelta(days=1))])
        rows = self.anon_rows("select id, terms, total_count from public.top_jobs(45, 24, 0, null, 'Fall 2027', null, null)")
        self.assertEqual(rows, [(self.board_copy["id"], ["Fall 2027", "Summer 2027"], 1)])

    def test_ambiguous_shortlink_does_not_merge_distinct_board_ids(self):
        second = {**self.board_copy, "id": "greenhouse:acme:124",
                  "url": "https://boards.greenhouse.io/acme/jobs/124"}
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([second, vansh], self.board_seen)
        relation = main_feed_relation()
        rows = self.anon_rows(f"select id from public.{relation} where title = 'SWE Intern'")
        self.assertEqual(sorted(r[0] for r in rows),
                         ["greenhouse:acme:123", "greenhouse:acme:124", "vanshb03:short"])

    def test_incompatible_seasons_are_not_merged(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im", "terms": ["Fall 2027"]}
        db.upsert_jobs([vansh], self.feed_seen)
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "vanshb03:short"])

    def test_vansh_can_match_a_simplify_only_identity(self):
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("delete from public.jobs where id = %s", (self.board_copy["id"],))
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([vansh], self.feed_seen)
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(rows, [(self.feed_copy["id"],)])

    def test_multiple_shortlinks_do_not_collapse_an_ambiguous_match(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im"}
        another = {**vansh, "id": "vanshb03:other", "url": "https://go.vansh.nyc/2Im"}
        db.upsert_jobs([vansh, another], self.feed_seen)
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(sorted(r[0] for r in rows),
                         ["greenhouse:acme:123", "vanshb03:other", "vanshb03:short"])

    def test_job_closed_on_its_board_is_hidden_even_if_a_feed_still_lists_it(self):
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.board_copy["id"],))
        relation = main_feed_relation()
        rows = self.anon_rows(f"select id from public.{relation}")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:789"])
        rows = self.anon_rows("select id from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:789"])

    def test_closed_feed_copy_preserves_board_terms(self):
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.feed_copy["id"],))
        rows = self.anon_rows(f"select id, terms from public.{main_feed_relation()} where id = %s",
                              (self.board_copy["id"],))
        self.assertEqual(rows, [(self.board_copy["id"], ["Summer 2027"])])
        rows = self.anon_rows("select id from public.top_jobs(45, 24, 0, null, 'Summer 2027', null, null)")
        self.assertIn((self.board_copy["id"],), rows)

    def test_identity_with_no_open_copies_is_hidden(self):
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("delete from public.jobs where id = %s", (self.board_copy["id"],))
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.feed_copy["id"],))
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where id = %s",
                              (self.feed_copy["id"],))
        self.assertEqual(rows, [])

    def test_closed_board_hides_matched_open_shortlink(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im"}
        db.upsert_jobs([vansh], self.feed_seen)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.board_copy["id"],))
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(rows, [])
        rows = self.anon_rows("select id from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertNotIn((vansh["id"],), rows)

    def test_closed_board_with_ambiguous_candidates_does_not_hide_shortlink(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im"}
        second = {**self.board_copy, "id": "greenhouse:acme:124",
                  "url": "https://boards.greenhouse.io/acme/jobs/124"}
        db.upsert_jobs([vansh, second], self.feed_seen)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (self.board_copy["id"],))
        rows = self.anon_rows(f"select id from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:124", vansh["id"]])
        rows = self.anon_rows("select id from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertIn((vansh["id"],), rows)

    def test_closed_shortlink_does_not_hide_matched_open_board(self):
        vansh = {**self.feed_copy, "id": "vanshb03:short", "source": "vanshb03",
                 "url": "https://go.vansh.nyc/1Im", "terms": ["Fall 2027", "Summer 2027"]}
        seen = self.feed_seen - timedelta(days=1)
        db.upsert_jobs([vansh], seen)
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("update public.jobs set closed_at = now() where id = %s", (vansh["id"],))
        rows = self.anon_rows(f"select id, terms, first_seen from public.{main_feed_relation()} where title = 'SWE Intern'")
        self.assertEqual(rows, [(self.board_copy["id"], ["Fall 2027", "Summer 2027"], seen)])


if __name__ == "__main__":
    unittest.main()
