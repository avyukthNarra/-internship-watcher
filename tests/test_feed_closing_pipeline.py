import json
import unittest
from unittest.mock import patch

import pipeline
import watcher


class FeedClosingPipelineTests(unittest.TestCase):
    def test_successful_feed_snapshots_are_passed_for_closing(self):
        jobs = [
            {"id": "simplify:kept", "feed": "simplify"},
            {"id": "vanshb03:kept", "feed": "vanshb03"},
        ]
        scans = [watcher.DiscoveredJobs(jobs, {}, {"simplify", "vanshb03"}),
                 watcher.DiscoveredJobs(jobs[1:], {}, {"simplify"})]
        scans[0].feed_present_ids = {"simplify": {"simplify:kept", "simplify:filtered"},
                                     "vanshb03": {"vanshb03:kept"}}
        scans[1].feed_present_ids = {"simplify": {"simplify:filtered"}}
        cfg = {"companies": [], "simplify": {"enabled": True}}
        with patch.object(pipeline.CONFIG_PATH.__class__, "read_text", return_value=json.dumps(cfg)), \
             patch.object(watcher, "validate_config"), \
             patch.object(watcher, "discover", side_effect=scans), \
             patch.object(pipeline.state_db, "load_health", return_value={}), \
             patch.object(pipeline.state_db, "save_health"), \
             patch.object(pipeline.db, "sync_default_top_companies"), \
             patch.object(pipeline.db, "upsert_jobs", return_value=set()), \
             patch.object(pipeline.db, "close_missing_jobs"), \
             patch.object(pipeline.db, "close_missing_feed_jobs", create=True) as close:
            pipeline.main()
            pipeline.main()
        self.assertEqual(close.call_args_list[0].args[0], {"simplify": {"simplify:kept", "simplify:filtered"},
                                                        "vanshb03": {"vanshb03:kept"}})
        self.assertEqual(close.call_args_list[1].args[0], {"simplify": {"simplify:filtered"}})


class RawFeedPresenceTests(unittest.TestCase):
    def setUp(self):
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)

    def test_simplify_raw_presence_ignores_filters_and_excludes_inactive(self):
        import time
        cfg = {"companies": [], "include_keywords": ["software"], "terms": ["Summer 2027"],
               "simplify": {"enabled": True, "url": "feed", "max_age_days": 14,
                            "company_keywords": ["Acme"]}}
        def listing(job_id, **fields):
            return {"id": job_id, "active": True, "is_visible": True,
                    "date_posted": time.time(), "company_name": "Acme", "title": "Software Intern",
                    "locations": ["Austin, TX"], "url": "https://example.com/" + job_id,
                    "terms": ["Summer 2027"], **fields}
        raw = [listing("old", date_posted=time.time() - 30 * 86400),
               listing("keyword", title="Hardware Intern"),
               listing("terms", terms=["Fall 2028"]),
               listing("company", company_name="Other"),
               listing("keep"), listing("inactive", active=False),
               listing("hidden", is_visible=False)]
        response = unittest.mock.Mock(status_code=200, headers={}, json=lambda: raw)
        with patch.object(watcher.requests, "get", return_value=response):
            result = watcher.discover(cfg)
        self.assertEqual({j["id"] for j in result}, {"simplify:keep"})
        self.assertEqual(result.feed_present_ids["simplify"],
                         {"simplify:old", "simplify:keyword", "simplify:terms",
                          "simplify:company", "simplify:keep"})
        self.assertNotIn("simplify:removed", result.feed_present_ids["simplify"])
        self.assertNotIn("simplify:inactive", result.feed_present_ids["simplify"])

    def test_simplify_not_modified_has_no_raw_snapshot(self):
        cfg = {"simplify": {"enabled": True, "url": "feed"}}
        def fetch(*args, **kwargs):
            watcher.SOURCE_HEALTH["feed"] = {"ok": True}
            return watcher.NOT_MODIFIED
        with patch.object(watcher, "source_items", side_effect=fetch):
            result = watcher.discover(cfg)
        self.assertNotIn("simplify", result.feed_present_ids)

    def test_unparseable_jobright_listing_invalidates_raw_snapshot(self):
        cfg = {"simplify": {"enabled": False}, "jobright": {"enabled": True, "repos": ["r"]}}
        valid = "| **[Acme](https://acme.example)** | **[SWE Intern](https://jobright.ai/jobs/info/abc123)** | Austin, TX | x | Jan 01 |"
        def fetch(url):
            watcher.SOURCE_HEALTH[url] = {"ok": True}
            return valid + "\n| malformed https://jobright.ai/jobs/info/def456 |"
        with patch.object(watcher, "get_text", side_effect=fetch):
            result = watcher.discover(cfg)
        self.assertNotIn("jobright", result.feed_present_ids)

    def test_other_feeds_capture_raw_ids_before_age_filters(self):
        from datetime import datetime, timedelta, timezone
        import time
        old = {"id": "old", "active": True, "date_posted": time.time() - 30 * 86400}
        cfg = {"simplify": {"enabled": False}, "vanshb03": {"enabled": True, "url": "v"},
               "jobright": {"enabled": True, "repos": ["r"], "max_age_days": 7}}
        date = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%b %d")
        row = "| **[Acme](https://acme.example)** | **[SWE Intern](https://jobright.ai/jobs/info/abc123)** | Austin, TX | x | " + date + " |"
        def fetch_v(*args, **kwargs):
            watcher.SOURCE_HEALTH["v"] = {"ok": True}
            return [old]
        def fetch_j(url):
            watcher.SOURCE_HEALTH[url] = {"ok": True}
            return row
        with patch.object(watcher, "source_items", side_effect=fetch_v), patch.object(watcher, "get_text", side_effect=fetch_j):
            result = watcher.discover(cfg)
        self.assertEqual(result.feed_present_ids, {"vanshb03": {"vanshb03:old"}, "jobright": {"jobright:abc123"}})
