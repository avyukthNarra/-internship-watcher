import json
import unittest

from project_config import (default_top_names, follow_up_days, is_excluded_top, load_personal_webhooks,
                            notifications_enabled, validate_config)


class TopRoutingTests(unittest.TestCase):
    def test_top_false_wins_over_company_keywords(self):
        with open("config.json") as f:
            cfg = json.load(f)
        names = {n.lower() for n in default_top_names(cfg)}
        for leaked in ("rockwell automation", "motorola", "sierra nevada corporation"):
            self.assertNotIn(leaked, names)
        # coverage unchanged: keyword still configured, and unrelated keywords stay top
        keywords = {k.lower() for k in cfg["simplify"]["company_keywords"]}
        self.assertIn("rockwell automation", keywords)
        self.assertTrue({"kla", "google", "garmin"} <= names)
        self.assertTrue(is_excluded_top("Motorola Solutions", cfg))
        self.assertFalse(is_excluded_top("Metalenz Inc", {"companies": [{"name": "Meta"}]}))

    def test_job_company_exclusion_does_not_catch_other_companies(self):
        # Real live-feed company names (Dec 15) against the real config.
        with open("config.json") as f:
            cfg = json.load(f)
        for other in ("Sierra", "General Dynamics", "Pivotal", "Inversion",
                      "APEX Analytix", "Apex Technology, Inc."):
            self.assertFalse(is_excluded_top(other, cfg), other)
        for same in ("Motorola Solutions", "Rockwell Automation", "Booz Allen Hamilton",
                     "CACI International Inc", "DV Trading LLC", "Perpay Inc.", "Apex",
                     "Schweitzer Engineering Laboratories (SEL)", "Sierra Nevada Corporation"):
            self.assertTrue(is_excluded_top(same, cfg), same)


class ConfigurationTests(unittest.TestCase):
    def test_workday_board_facets_cannot_be_combined_with_searches(self):
        company = {"name": "Example", "ats": "workday", "tenant": "example",
                   "site": "Careers", "host": "wd5",
                   "workday_facets": {"type": ["intern"]},
                   "workday_searches": [{"search_text": "intern"}]}
        with self.assertRaisesRegex(ValueError, "workday_searches"):
            validate_config({"companies": [company]})

    def test_workday_search_count_limit(self):
        company = {"name": "Example", "ats": "workday", "tenant": "example",
                   "site": "Careers", "host": "wd5"}
        search = {"search_text": "intern"}
        validate_config({"companies": [{**company, "workday_searches": [search] * 5}]})
        with self.assertRaisesRegex(ValueError, "workday_searches"):
            validate_config({"companies": [{**company, "workday_searches": [search] * 6}]})

    def test_workday_facets_and_page_limit(self):
        company = {"name": "Example", "ats": "workday", "tenant": "example",
                   "site": "Careers", "host": "wd5"}
        validate_config({"companies": [{
            **company, "max_pages": 20,
            "workday_facets": {"workerSubType": ["intern", "student"], "timeType": ["part"]},
        }]})
        for facets in (None, [], {}, {str(i): ["intern"] for i in range(6)},
                       {1: ["intern"]}, {"": ["intern"]}, {"  ": ["intern"]},
                       {"type": "intern"}, {"type": []}, {"type": [1]},
                       {"type": [""]}, {"type": ["  "]}):
            with self.subTest(facets=facets), self.assertRaisesRegex(ValueError, "workday_facets"):
                validate_config({"companies": [{**company, "workday_facets": facets}]})
        for max_pages in (0, 21, True, "20"):
            with self.subTest(max_pages=max_pages), self.assertRaisesRegex(ValueError, "max_pages"):
                validate_config({"companies": [{**company, "max_pages": max_pages}]})

    def test_workday_search_configuration(self):
        company = {"name": "Example", "ats": "workday", "tenant": "example",
                   "site": "Careers", "host": "wd5"}
        validate_config({"companies": [{**company, "workday_searches": [
            {"search_text": "internship"}, {"search_text": "intern", "facets": {"type": ["intern"]}},
        ]}]})
        for searches in (None, [], ["intern"], [{}], [{"search_text": 1}],
                         [{"search_text": " "}], [{"search_text": "intern", "extra": True}],
                         [{"search_text": "intern", "facets": {"type": []}}]):
            with self.subTest(searches=searches), self.assertRaisesRegex(ValueError, "workday_searches"):
                validate_config({"companies": [{**company, "workday_searches": searches}]})

    def test_bad_feed_options_fail_before_a_scan(self):
        invalid = [
            ({"simplify": []}, "simplify must be an object"),
            ({"simplify": {"company_keywords": "Postman"}}, "simplify.company_keywords"),
            ({"simplify": {"max_age_days": True}}, "simplify.max_age_days"),
            ({"jobright": {"repos": "internships"}}, "jobright.repos"),
            ({"jobright": {"enabled": "false"}}, "jobright.enabled"),
            ({"jobright": {"missing_grace_days": 0}}, "jobright.missing_grace_days"),
            ({"jobright": {"missing_grace_days": True}}, "jobright.missing_grace_days"),
            ({"keep_unknown_terms": "false"}, "keep_unknown_terms"),
        ]
        for options, message in invalid:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                validate_config({"companies": [], **options})

    def test_invalid_webhook_mapping_does_not_partially_modify_environment(self):
        environ = {"PERSONAL_WEBHOOKS_JSON": json.dumps({
            "DISCORD_WEBHOOK_MEMBER": "https://discord.test/member", "OTHER_TOKEN": "bad",
        })}
        before = dict(environ)
        with self.assertRaises(ValueError):
            load_personal_webhooks(environ)
        self.assertEqual(environ, before)

    def test_webhook_mapping_preserves_explicit_environment_override(self):
        environ = {
            "PERSONAL_WEBHOOKS_JSON": '{"DISCORD_WEBHOOK_MEMBER":"mapped"}',
            "DISCORD_WEBHOOK_MEMBER": "explicit",
        }
        load_personal_webhooks(environ)
        self.assertEqual(environ["DISCORD_WEBHOOK_MEMBER"], "explicit")

    def test_partial_credentials_do_not_enable_delivery(self):
        self.assertFalse(notifications_enabled({}, {"SMTP_USER": "member"}))
        self.assertFalse(notifications_enabled(
            {}, {"NOTION_TOKEN": "token", "NOTION_PARENT_PAGE_ID": "parent"}))
        self.assertTrue(notifications_enabled({}, {"SMTP_USER": "member", "SMTP_PASS": "password"}))
        cfg = {"profiles": {"u": {"webhook_env": "DISCORD_WEBHOOK_MEMBER"}}}
        self.assertTrue(notifications_enabled(cfg, {"DISCORD_WEBHOOK_MEMBER": "hook"}))

    def test_zero_follow_up_days_overrides_both_defaults(self):
        cfg = {"follow_up_days": 21, "profiles": {"u": {"follow_up_days": 0}}}
        self.assertEqual(follow_up_days(cfg, "u"), 0)
        self.assertEqual(follow_up_days(cfg, "other"), 21)
        self.assertEqual(follow_up_days({}, "other"), 14)


class JobrightGraceDefaultTests(unittest.TestCase):
    def test_default_missing_grace_is_thirty_days(self):
        import project_config
        self.assertEqual(project_config.DEFAULT_JOBRIGHT_MISSING_GRACE_DAYS, 30)
