# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The repository has never been tagged. The owner picks the version when merging: treat current `main` as `1.0.0`, and this branch as `1.1.0` (new features, existing `config.json` keys unchanged). Entries stay under Unreleased until then.

For semver here, a major bump means a breaking change to `config.json`, the state file formats, or the workflow's required secrets. A minor bump adds a feature or source. A patch is a fix with no new config.

## [Unreleased]

- Close jobs missing or inactive in successfully fetched aggregate feeds based on raw listings, with a guard against unexpectedly small snapshots. Closed feed copies no longer hide other open copies; direct-board closures remain authoritative.

- The website also combines unambiguous vanshb03 shortlinks with matching board or feed postings, keeping the board URL and merged season terms; ambiguous or incompatible-season postings remain separate. Requires migration `20261201000000_vansh_feed_dedup.sql`.

- The website also combines unambiguous vanshb03 shortlinks with matching board or feed postings, keeping the board URL and merged season terms; ambiguous or incompatible-season postings remain separate. Requires migration `20261201000100_vansh_feed_dedup.sql`.
- The website feed shows each job once and hides closed jobs. A new `public.feed_jobs` view keeps one row per job identity (preferring the direct-board row, dated when the job was first seen anywhere, with season terms merged from every copy) and drops identities closed on their direct board; the main feed and `top_jobs` read it. Needs migration `20261130000000_feed_dedup.sql`.
- Removed the git results-repository Workday handoff (`workday_fetch.py --push`, the `WORKDAY_RESULTS` file override and `run_workday.ps1`'s git fallback); Supabase is the only laptop path. `--out` and `--dry-run` remain for debugging, and `-ResultsDir` is accepted but ignored so already-installed tasks keep starting. Removed the unused `norm_key()` helper. Docs now describe Supabase as the only Workday path, and `sai_docs` written for the legacy bot are marked historical.
- The `internship-pinger` Worker now dispatches and monitors several workflows: by default this repo's `pipeline.yml` and the Discord bot's `watch.yml`. It is configurable with `TARGETS` (`owner/repo:workflow.yml`, comma-separated) and falls back to the old `REPO` behaviour. This replaces GitHub's best-effort cron, which was running the pipeline only every 6–9 hours.
- Optional laptop dead-man's switch: when the user environment variable `WORKDAY_HEALTHCHECK_URL` holds a healthchecks.io ping URL, `laptop/run_workday.ps1` pings start, success and failure, so missed or failed Workday runs send an alert.
- Fixed `laptop/run_workday.ps1` on Windows PowerShell 5.1: `--db` was passed to Python as single characters, and any stderr line from `git pull` or Python aborted the run. Native commands are now judged by exit code. The scheduled task's time limit is 20 minutes (a one-worker gaming-mode run takes about 8), and on Windows 10 21H2+/11 it starts through `conhost --headless` so no console window steals focus from a full-screen game.
- Laptop Workday results tolerate 5 minutes of clock skew, ignore boards no longer in `config.json`, reject URLs with whitespace or control characters and oversized titles/locations, and require TLS to remote databases. `workday_results.data` is capped at 5 MB in the database, and a server `Retry-After` is capped at 6 hours.
- Direct Workday scans stop after 40 relevance-ranked results and run at most hourly; Cloudflare blocks skip the remaining Workday boards without raising source-down alerts.
- Added an optional Windows laptop fetcher and private-repository handoff for Workday, with validation, freshness checks, and setup documentation.
- Added 94 verified direct company boards (79 Greenhouse/Lever/Ashby, 15 Workday) and 20 TOP-routing company keywords from the 120-day internship coverage review; Workday coverage now uses the 20-board cap.
- Tech-adjacent roles are kept: SimplifyJobs `Product` is included, and `sales`/`marketing` are no longer excluded (so PM, technical marketing and sales-engineering internships arrive). `Fall 2027` was added to `terms`.
- Quiet re-seeding now also covers direct company boards: when global filters or alert-channel roles change, already-open board postings are recorded silently. A fresh install with no completed scan delivers normally.
- Workday boards are kept only where the laptop finds internships missing from the aggregate feeds (measured 2026-11-25). Removed Salesforce, Adobe, Blue Origin, Disney, Johnson & Johnson, Micron, Leidos and Xcel Energy (feeds already cover them); added Hewlett Packard Enterprise, KLA, Rockwell Automation, AeroVironment and Motorola Solutions. 17 Workday boards.
- Workday postings now share one identity across feeds and the board (company site plus job slug), so a posting first alerted from SimplifyJobs or vanshb03 is not re-alerted when the Workday board sees it.
- Removed `internal` from `exclude_keywords`: it dropped real roles such as "Software Engineer Intern, Internal Apps" and was unnecessary because keyword matching is whole-word.
- Mechanical engineering internships are no longer excluded (they route to the hardware channel); `human resources` is now excluded.
- Alert channels: SWE adds security/cybersecurity, ML adds perception/autonomy, Embedded adds robotics/controls/mechatronics, Hardware adds mechanical/systems engineering/integration and test/reliability, and a new Product channel (`DISCORD_WEBHOOK_PRODUCT`, SimplifyJobs Product plus PM/TPM titles). The website gains a Product role chip.
- The laptop Workday fetcher runs up to 3 companies in parallel (`--workers`, 1–4) with staggered starts; `run_workday.ps1` switches to one company at a time at idle priority while VALORANT is running.
- Adapted to the Supabase pipeline: `db.sync_default_top_companies` skips `"top": false` boards, and `pipeline.py` keeps the Workday `skipped`/`last_attempt`/`retry_at` health fields so the hourly throttle works. Removed the static `web/` draft in favour of `site/`.
- Laptop Workday results can go to Supabase: new `public.workday_results` table and restricted `workday_laptop` login (migration `20261129000000`), `workday_fetch.py --db`, and `"workday_source": "laptop"` in `config.json` makes `pipeline.py` read them (fresh within 3 hours, otherwise Workday is skipped quietly). The git results repo remains as an alternative.
- Workday deep review (2026-11-29): checked 124 Workday companies (TOP list, well-known tech/hardware/defense/fintech recruiters, and any with 10+ relevant postings a year) against the feeds from a home network. Added 12 with US internships the feeds miss: ASML, Applied Materials, Analog Devices, HP Inc., Walmart, The Aerospace Corporation, Entegris, Nissan, Allegion, Schweitzer Engineering Laboratories, Sierra Nevada Corporation and Vanguard (29 Workday boards). `max_pages` 10 for boards with relevant postings ranked past #100 (NVIDIA, RTX, Marvell, Northrop Grumman, GE Vernova, ASML, Applied Materials, Sierra Nevada).
- `laptop/install_task.ps1` gains `-NoPassword` (S4U logon: runs signed out without storing a password; needs an elevated PowerShell) and `-Disabled`. `run_workday.ps1` reads `WORKDAY_DATABASE_URL` from the saved user variable if the task environment lacks it.
- Role keywords broadened so non-top boards stop dropping real engineering internships (about 300 titles in the 2026-11-25 snapshot): Hardware adds avionics, propulsion, aerospace, GNC/guidance/navigation, flight, test engineering, integration, payload, structures, loads, materials, process engineering, additive, nuclear, satellite/spacecraft and similar; SWE adds IT/cyber, programming, automation, database, UX/user experience and QA.
- Hardware role keywords scoped to CPEN/CS/EE: keeps avionics, GNC/guidance/navigation, flight software, test engineering, integration, satellite/spacecraft and controls; drops mechanical/aero-only words (propulsion, structures, loads, aerodynamics, materials, process/additive, nuclear, mechanisms, payload, manufacturing). `mechanical` is excluded again.
- Company entries accept `"top": false`: the board is read directly but posts to the main channel and keeps only titles matching an alert-channel role. Most newly added boards use it.
- `jobs.json` entries gain a `roles` array (`SWE`, `Data`, `ML/AI`, `Research`, `Embedded`, `Hardware`, `Quant`) derived from `alert_channels` with the watcher's channel matching. The page infers roles from titles when the field is missing.

- Added a paginated Workday source and verifier support; configured the verified NVIDIA, Salesforce, Adobe, Blue Origin, and Boston Dynamics boards.

### Added
- Laptop Workday scans default to five pages, allow per-board `max_pages` from 1–10 (NVIDIA uses 10), and persist an escalating cooldown after blocks. The Windows task defaults to every 30 minutes and supports 10–60 minutes.
- Direct boards for Rivian, Applied Intuition, Sentry, Zscaler, Chicago Trading Co. (three boards), and XTX Markets.
- Public-safe `jobs.json` export for globally matching internships, with 45-day retention, bounded size, and a fictional front-end sample.
- Static read-only internship browser in `web/` (search, company/term/location/new/top filters, newest-first sort) with fictional `sample-jobs.json`. Hosting and live data publishing wait on the owner.
- `alert_channels`: shared Discord channels matched on `roles`, `exclude_roles`, `companies`, `locations`, `terms`, `categories`. Shipped role channels: `swe`, `data`, `research`, `ml`, `embedded`, `hardware`, `quant` (silent until their webhooks exist). Channels must set at least one include filter.
- `vanshb03` aggregate feed (`vanshb03` config block; 3-day window).
- `simplify.include_categories`, `category_exclude`, `category_roles`: pull whole SimplifyJobs categories (Hardware, Quant).
- 28 company boards (hardware, quant, startups) and the `Summer2027-Internships` Simplify path.
- `discover_boards.py`: read-only board finder (`--names`, `--yc`, `--industry`).
- `net_safety.py`: public-IP, redirect-checked, size-capped fetching for applied links.
- `trim_health_noise.py`: skips `health.json`-only state commits.
- `allowed_user_ids` allowlist and per-message and per-run caps for applied-link intake.
- `max_delivery_attempts` (default 20) and a `dead` ledger for parked deliveries.
- ETag conditional requests for the SimplifyJobs feed.
- Dependabot for pip and GitHub Actions; `requests` pinned.
- `sai_docs/`: context, security audit, optimizations, scraper guide, todo, owner checkout.
- `state_snapshot.py`: validates and captures immutable, checksummed state generations and restores them safely.

### Changed
- SimplifyJobs now includes Software and AI/ML/Data categories. Aggregate feed filter changes quietly seed previously posted matches while preserving alerts for postings after the last completed scan.
- New company boards silently record their current postings on the first successful fetch; subsequent postings can alert. Existing boards retain their behavior and aggregate feeds are unchanged.
- Keyword matching is whole-word, so "intern" no longer matches "International".
- `N/A`, `TBD`, `unknown`, and `none` seasons are treated as unknown (`keep_unknown_terms` decides).
- A single stale source no longer fails the run; only broad outages (more than 5 stale sources, or 10% of sources), stuck deliveries, or sync errors do.
- A source down 5h+ opens a `source-down` GitHub issue, closed on recovery or removal, and can dispatch `source-doctor.yml` to investigate when `SOURCE_DOCTOR_ENABLED` is set.
- Old Mission Capital moved to its Ashby board.
- New `exclude_keywords`: civil engineering, chemical, chemistry, structural, geotechnical, hvac, welding.

### Fixed
- Updated Browserbase and Sword Health to their verified Greenhouse boards.
- SMTP now verifies certificates.
- Untrusted feed fields are cleaned; Discord link text is escaped.
- Host checks use dot boundaries, and ATS URL parts are quoted.
- Pinger alerts send `allowed_mentions: { parse: [] }`.

### Security
- Open until the owner acts: S1 (secrets reachable from branch workflows), S2 (`notion_state.json` publishes a user's Discord ID, name, and application URLs), branch protection. See `sai_docs/05-owner-checkout.md`.
