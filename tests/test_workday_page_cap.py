import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pipeline
import watcher
import workday_fetch
import workday_results


BOARD = 'nvidia/NVIDIAExternalCareerSite/wd5'
COMPANY = {'name': 'NVIDIA', 'ats': 'workday', 'tenant': 'nvidia',
           'site': 'NVIDIAExternalCareerSite', 'host': 'wd5', 'max_pages': 1}
CFG = {'companies': [COMPANY], 'simplify': {'enabled': False},
       'vanshb03': {'enabled': False}, 'jobright': {'enabled': False}}


class WorkdayPageCapTests(unittest.TestCase):
    def setUp(self):
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)
        self.addCleanup(setattr, watcher, 'WORKDAY_RESULTS_LOADER', None)
        watcher.WORKDAY_RESULTS_LOADER = None

    def test_capped_board_keeps_previously_open_job_in_both_paths(self):
        postings = [{'externalPath': f'/job/A/{i}', 'title': 'Intern', 'locationsText': 'USA'}
                    for i in range(41)]
        def response(*args, **kwargs):
            offset = kwargs['json']['offset']
            return Mock(status_code=200, headers={}, json=lambda: {'total': 41, 'jobPostings': postings[offset:offset + 20]})
        past_cap = f'workday:{BOARD}:/job/A/40'
        for laptop in (False, True):
            with self.subTest(laptop=laptop):
                watcher.SOURCE_HEALTH.clear()
                watcher.WORKDAY_RESULTS_LOADER = None
                cfg = {**CFG, **({'workday_source': 'laptop'} if laptop else {})}
                if laptop:
                    with patch.object(watcher.requests, 'post', side_effect=response):
                        data = workday_fetch.collect(cfg, dry_run=True)
                    workday_results.validate_results(data, [BOARD])
                else:
                    data = None
                open_ids = {past_cap}
                def upsert(jobs, now):
                    open_ids.update(job['id'] for job in jobs)
                    return set()
                def close(sources, seen, now):
                    if f'workday:{BOARD}' in sources:
                        open_ids.intersection_update(seen)
                with patch.object(pipeline.CONFIG_PATH.__class__, 'read_text', return_value=json.dumps(cfg)), \
                     patch.object(pipeline.state_db, 'load_health', return_value={}), \
                     patch.object(pipeline.state_db, 'save_health'), \
                     patch.object(pipeline.db, 'sync_default_top_companies'), \
                     patch.object(pipeline.db, 'upsert_jobs', side_effect=upsert), \
                     patch.object(pipeline.db, 'close_missing_jobs', side_effect=close), \
                     patch.object(workday_results, 'read_results_db', return_value=data), \
                     patch.dict('os.environ', {'DATABASE_URL': 'unused'}), \
                     patch.object(watcher.requests, 'post', side_effect=response), \
                     patch.object(watcher.time, 'sleep'):
                    self.assertEqual(pipeline.main(), 0)
                self.assertIn(f'workday:{BOARD}:/job/A/0', open_ids)
                self.assertIn(past_cap, open_ids)
