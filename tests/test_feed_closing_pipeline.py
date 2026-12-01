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
        self.assertEqual(close.call_args_list[0].args[0], {"simplify": {"simplify:kept"},
                                                        "vanshb03": {"vanshb03:kept"}})
        self.assertEqual(close.call_args_list[1].args[0], {"simplify": set()})
