"""The website feed must show each job once and hide closed jobs.

These run the real migrations on Postgres (the CI `db` job) and query the feed
the same way the site does: the relation `site/src/app/page.tsx` selects from
for the main feed, and the `top_jobs` function for the top-company feed, both
as the `anon` role.
"""
import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import psycopg

import db
from job_utils import job_identity

TEST_URL = os.environ.get("TEST_DATABASE_URL")
ROOT = Path(__file__).resolve().parents[1]
BOARD_URL = "https://boards.greenhouse.io/acme/jobs/123"


def main_feed_relation():
    """The table or view the site's main feed reads (page.tsx)."""
    page = (ROOT / "site/src/app/page.tsx").read_text(encoding="utf-8")
    match = re.search(r'supabase\.from\("(\w+)"\)\.select\("id,company,title', page)
    if not match:
        raise AssertionError("could not find the main feed query in site/src/app/page.tsx")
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
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("set role anon")
            return conn.execute(query, params).fetchall()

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
        rows = self.anon_rows(f"select id from public.{relation}")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])
        rows = self.anon_rows("select id from public.top_jobs(45, 24, 0, null, null, null, null)")
        self.assertEqual(sorted(r[0] for r in rows), ["greenhouse:acme:123", "greenhouse:acme:789"])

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

    def test_closed_feed_copy_does_not_hide_open_board_copy(self):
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
