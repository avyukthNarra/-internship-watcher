# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

1.0.0 is `main` as it stood before the 1.1.0 release; it was never tagged. Record new changes under Unreleased; the owner picks the version and tags a release.

For semver here, a major bump means a breaking change to `config.json`, the state file formats, or the workflow's required secrets. A minor bump adds a feature or source. A patch is a fix with no new config.

## [Unreleased]

### Added

- Company boards for Collaborative Robotics, Legend Biotech, REGENT, Minitab, Fanatics Collectibles, MORSE Corp, Planet Labs, Galaxy Digital, Samsung Semiconductor, TerraPower and Tanium (each has US tech internships missing from all three feeds).
- Workday boards can set `workday_facets` to filter search results by facet ID and value IDs.
- Workday boards can set `workday_searches`: up to five searches, each with search text and optional facets (not combined with board-level `workday_facets`). The collector combines results by job path and applies the configured page cap to each search.
- Migration `20261218000100_jobright_check_candidates.sql` grants the laptop read access to open Jobright IDs absent from complete feed snapshots for at least a day.
- The laptop checks up to eight missing Jobright listings per run and reports their status in the Workday handoff.
- Add deterministic PR checks: `ruff` (`F`, `E9`), `pyright` (basic mode, non-blocking in CI), `gitleaks` (blocking with narrow allowlists), `.pre-commit-config.yaml`, `requirements-dev.txt`, and a `lint` job in `.github/workflows/test.yml`.

### Changed

- Workday boards can set `max_pages` up to 20 on both the direct and laptop fetch paths.
- Workday boards using facets or custom searches require at least 24 hours of confirmed absence before closing a missing job.
- After a complete Jobright scan, the pipeline can close listings absent for at least a day when the detail page confirms removal. Release the pipeline reader to `main` and apply the candidate-view migration before running the updated laptop collector.

### Fixed

- Shield AI’s board moved from Lever (`shieldai`, now empty) to Ashby (`shield`).
- Jobright detail-closure database errors and Workday detail-candidate read errors no longer interrupt the rest of their respective runs.
- Still-listed feed jobs keep a current last-seen time, so the site’s 45-day window does not drop them.
- Exclude pharmacy intern and pharmacy grad intern listings while retaining technical roles in pharmacy.

## [1.1.0] - 2026-12-18

Rollout: apply migrations `20261214000500_vansh_feed_dedup.sql` and `20261215000100_site_analytics.sql`, then `20261218000000_feed_snapshot.sql` immediately before this reaches `main`. No new config key or secret.

### Added

- Job data checks: the pipeline's health summary now carries open jobs (site window), a rolling 24 h maximum, the newest first-seen time and the website postings snapshot time. The alert Worker posts **Job data** incidents to Discord `#alerts` when open jobs are 0 or fall by more than half in 24 h, nothing new is first seen in 24 h, or the postings snapshot is over 36 h old. Failed reads are reported as unknown and never fail the run. No migration or new secret. Deploy the pipeline before the Worker.
- Site: the tracker marks saved roles whose posting has closed with a "Posting closed" badge (the link still works), adds an All / Open / Closed postings filter, and the CSV export gains a `postingClosed` column.
- Add privacy-conscious page-view collection and owner-only site and product analytics.
- Site: public `/status` page (reads the pinger's `status.json`, or `STATUS_JSON_URL`; calm fallback when unavailable) and owner-only `/analytics` page (traffic cards with change vs the previous window, bar chart, tabbed breakdowns, hour/weekday heatmap, product metrics) with a footer link to Status. `/analytics` needs the analytics migration and owner rows in `site_owners`.
- The pinger exposes a public, safe status feed, dispatches website postings every 12 hours, and labels recovery alerts as resolved.
- Close Jobright listings after 30 days absent from complete rolling-window snapshots; configure the delay with `jobright.missing_grace_days`. Invalid or unexpectedly small snapshots cannot trigger closure, and reappearance resets the timer.
- Resolve vanshb03 shortlinks to canonical job identities with a bounded, paced HEAD/GET resolver and a durable private `state_docs` cache. Backfill the website’s 45-day window without changing IDs, history, timestamps, or closure state; failures retain the existing conservative fuzzy fallback. The feed view aggregates identity/group metadata once instead of rescanning it per output row. Apply `20261214000500_vansh_feed_dedup.sql` after the existing migrations for that fallback; no new table, dependency, or secret is required.
- Database: migration `20261218000000_feed_snapshot.sql` adds the `feed_jobs_snapshot` materialized view, `refresh_feed_snapshot()` and `save_job()`, and turns `feed_jobs` into a view over the snapshot (new columns `last_seen`, `member_identities`). Apply it immediately before this code reaches `main`, after confirming the pipeline's `DATABASE_URL` role can execute `public.refresh_feed_snapshot()`. No new config key or secret.

### Changed

- Analytics counts open feed jobs by last sighting, matching the website’s 45-day window. New discoveries still use the first sighting.
- Site: the feed includes roles first seen more than 45 days ago that are still open (the default window uses the last time an open copy was seen; "posted within" filters, new-job counts and first-seen labels still use the first sighting), stays newest-first across pages, and loads from a snapshot built once per pipeline run instead of regrouping all history on every request.
- Pipeline: feed closures and their replacement listings commit in one transaction; the public feed snapshot is refreshed after every run that wrote to the database (a failed refresh fails the run); the job-data alert counts the same open roles the site shows.
- Quarantine malformed listings without interrupting healthy sources.
- Site: declare `@eslint/eslintrc` as a dev dependency (the ESLint config imports it directly; it was only available transitively).
- Pinger: Discord `#alerts` messages read plainly: friendly names (Pipeline, Website postings refresh, Discord bot (legacy), Job sources, Alert Worker config), plain-English reasons, and `🔴 Problem:` / `⏰ Still failing:` / `✅ Resolved:` prefixes with how long a problem has lasted. Run links, embed suppression, the 1950-character cap and `/status.json` are unchanged; alerts queued before the update still deliver.
- Reduce database round trips when confirming missing company-board jobs by batching board closure operations.
- Exclude configured non-tech job titles across sources, close existing matches through source-specific rules, and avoid assigning a tech category to titles without a technical signal.
- Company-board jobs now close only after a second successful scan confirms they have been missing for at least 24 hours.
- Site: the search watch now backs off on HTTP 429 (honoring `Retry-After`, bounded to 5 s–10 min) instead of retrying right away or showing an error; job details hide "First seen" when the date is missing or invalid instead of throwing.
- Docs: `laptop/README.md` now explains the Supabase-only Workday path (data flow, detail checks, debugging flags, troubleshooting).
- The alert Worker supports an optional independent healthchecks.io heartbeat for missed ticks, Worker crashes and failed alert delivery.

### Fixed

- Site: a vansh shortlink and a board listing count as one role only when each was live within 30 days of the other's first sighting, so an old match no longer hides a new opening or gives it an old date.
- Site: tracker entries follow a role across its copies. A role saved under its shortlink stays saved after it merges with the board listing, saving from two tabs reuses the existing entry and shows its stored status, and recommendations skip roles already tracked.
- Pinger: verify missing stuck run attempts before resolving their alerts.
- Pinger: use the latest successful completion for status, freshness and recovery.
- Pinger: cancel an undelivered recovery when the incident recurs.
- Count explicit inactive feed listings when checking snapshot coverage.
- Prevent incomplete Workday results from closing absent jobs.
- Restore a database feed test hidden by a duplicate method name.
- Fix: tracker history no longer drops events when a page of roles has more than 500 of them; events are read in pages ordered by time then ID.
- Fix: `/api/collect` is limited per client address (Vercel `x-forwarded-for` first hop, then `x-real-ip`; 120 requests a minute per server instance) before the body is parsed or Supabase is called, answers 429 when over quota and 413 for bodies over 2 KB. The SQL per-visitor guard is unchanged. The limiter is per instance, not a global quota.
- Fix: analytics records only known page templates (`/`, `/tracker`, `/settings`, `/status`, `/analytics`, `/login`); any other path is stored as `/other`, so emails or tokens in a URL path are never persisted.
- Fix: unsaving a role from the feed no longer deletes tracker notes or application details. The delete only runs for the exact row version the feed saw and only while the row has no notes, applied date or follow-up date; otherwise it is refused with a message to remove the role from the tracker.
- Fix: tracker posting status and filters consider all copies of the same job identity.
- Fix: public status shows a stuck older run as degraded ("Run exceeded its deadline") and orders the last outcome by completion; analytics no longer counts the site as its own referrer and shows session metrics as no data for a window with no visits.
- Correct analytics bounce rates, inactivity sessions and deduplicated 45-day open feed totals. Label visitor-days and raw discoveries explicitly. Require a server-only analytics writer. Refresh visible status tabs and preserve the last completed result during normal workflow queues.
- Fix: analytics charts keep quiet hours and days as zero bars in time order.
- Fix job-data alerts so zero, an unavailable maximum, or an aged-out peak cannot falsely resolve a drop; recovery requires two verified checks against the retained reference. Malformed hourly history is discarded safely, and the website workflow is named **Website checks**.
- Fix: companies marked `"top": false` no longer leak into the default top-company list (and the site export's `top` flag) when they also match `simplify.company_keywords` (e.g. Rockwell Automation, Motorola, Sierra Nevada). Coverage is unchanged: their postings are still collected.

### Removed

- The `planning-docs` CI guard: `.gitignore` now keeps every top-level `*_docs/` folder untracked.

## [1.0.0]

- Retired Notion tracker sync, pin prompts and applied-link collection. Legacy delivery queues skip retired destinations without replaying successful alerts. Historical records and Notion employer listings are unchanged.
- Discord alerts are compact: links no longer expand into GitHub preview cards, and the internal event ID line is gone (still kept in the Worker's state for deduplication).

- Removed the legacy bot's unused `state_snapshot.py` and `trim_health_noise.py` (and their tests); nothing in the pipeline used them. `HANDOFF.md` now keeps only the current release handoff and useful commands; its Nov 29 historical notes moved to the developer's working docs.

- Branch model documented in `CLAUDE.md` and `README.md`: `main` (production) ← `dev` ← `sai-dev` / `avy-dev` ← feature branches. Avy's planning docs (`dbplan.md`, `findings.md`, `todo.md`, `IMPROVEMENTS.md`, `docs/next-steps.md`) moved to `avy_docs/` on `avy-dev`; references now point there.

- Removed `sai_docs/` from main: they are Sai's working docs and live on the `sai-dev` branch only. The folder is gitignored so it can't come back into main through another branch.

- Keep the original discovery date across all copies of a listing, even after its earliest feed copy closes.

- Capped Workday boards now close missing jobs only after the laptop confirms removal through an individual detail check; live jobs, 429s and ambiguous failures remain open. Checks rotate across at most 50 open IDs per run with one-second gaps and existing block backoff. Apply `20261214000400_workday_check_candidates.sql` to grant the restricted laptop role read-only access to open Workday IDs; update the pipeline before the laptop (steps in `sai_docs/09-workday-laptop.md` on the [`sai-dev` branch](https://github.com/Internship-Watcher/internship-watcher/tree/sai-dev/sai_docs) (Sai's working docs, not on main)). Uncapped boards are unchanged.

- Late backup schedules log warnings while dispatched workflows are healthy. Ignore only three confirmed stuck GitHub queue records, not later attempts.
- Worker monitoring now confirms problems on the next tick, persists incidents/outbox in an `INCIDENTS` SQLite Durable Object, retries failed Discord delivery, deduplicates incidents, reminds hourly and sends one confirmed all-clear. It catches failed/cancelled runs hidden by newer successes, stuck queues/runs, disabled workflows, missing schedules, API failures and unknown timestamps. Website/test/source-doctor workflows are monitor-only defaults. Owner provisioning and a sufficient Worker subrequest budget are required.
- Pipeline source health can be sent to authenticated Worker `POST /health` using `PIPELINE_HEALTH_URL` and `PIPELINE_HEALTH_TOKEN` (optional for local runs). Individual failed/blocked sources alert after five hours; stale/missing laptop Workday results alert after next-tick confirmation without the additional 12-hour Supabase grace. Missing/stale health is explicit and never clears existing outages; no database credentials or private health artifacts are exposed. See `internship-pinger/README.md` for rollout.
- The alert Worker supports an optional independent healthchecks.io heartbeat for missed ticks, failed checks and failed alert delivery.

- Board and feed fetches now honor `Retry-After` (capped at 30 seconds) on HTTP 429 and 503 instead of retrying after a fixed 1–2 seconds.
- The repository moved to `Internship-Watcher/internship-watcher`. The alert Worker's default targets, its README, the laptop setup steps and `CLAUDE.md` now use the new name. GitHub redirects the old name for web and git but not for workflow dispatches, so a deployed Worker must also have its `TARGETS` updated.
- Search watches page through new matches without replaying old ones and clear read alerts for any posted window.

- Monitor the twice-daily website postings refresh for failures and 14-hour staleness, and correct the production rollout order.
- Remove duplicate Cursor defaults, and match company keywords case-insensitively so mixed-case keywords such as "Anysphere" route jobs to the top channel.

- Detect the local time zone without refreshing the feed, so a first-visit filter click is not lost.
- Empty Latest searches suggest the shortest wider time window or another degree level with matches, preserving other filters and showing counts.
- State-name searches recognize two-word US states and compact city/state pairs, and no longer mistake “Canada” for a CA suffix.
- Watch one Latest search on this device for new matches in the open feed tab, with optional desktop notifications.
- Search matches role abbreviations as whole terms and understands NYC and SF. The result summary explains expansions and lets users clear just the query.
- `npm run verify:postings` reports the first snapshot expiry and exits with code 2 when 12 hours or less remain.

- Fixed the full-row job link intercepting “Not interested” clicks. Browser checks now exercise dismissal, refill and undo on mobile and desktop.
- Production posting refresh verifies the published snapshot via the public site API against all three generated files. `npm run verify:postings` checks freshness independently.

- Job details support Jobright summaries, SmartRecruiters and dotted Ashby board names. Individual Jobright and SmartRecruiters pages are requested only when opened, not indexed in bulk.
- For you now supports account-specific “Not interested” and undo without changing tracker history. Apply `20261213000100_recommendation_dismissals.sql` to enable it.
- The site bundles Inter and JetBrains Mono from npm instead of requesting Google Fonts during production builds.

- Website CI now checks tests, lint, TypeScript and production builds without account credentials. A separate best-effort scheduled workflow publishes public posting metadata to Supabase for immutable deployments. Apply `20261213000000_posting_snapshot.sql`, seed on `main`, then enable `POSTING_INDEX_SOURCE=supabase`. Local files remain the default.

- Tracker filters and sorting now apply before pagination. CSV exports include all matching applications, not just loaded rows. Status and note edits reject stale versions instead of overwriting newer changes.

- Website redesign (INTRN). A dark-first, dense feed: degree tabs (undergrad / grad), a filter bar (search, category, posted-within, term, location, your companies), a "your companies" digest, time-grouped rows with a since-your-last-visit divider, inline Save / Applied and ★, and Load more (50 at a time). Also a restyled tracker (status chips, sortable table, history popover, CSV export), single-page auto-saving settings with chip pickers and company presets, a new login card, a persistent light / dark toggle, and a mobile bottom tab bar. Degree level and category are inferred from titles until the database has columns for them. See [site setup](site/README.md).
- Workday scans no longer close unseen jobs when a board hits its page cap; fetched jobs still update. Capped boards require individual laptop removal checks before closing missing jobs; raising laptop `max_pages` can reduce that backlog. Direct scans retain their two-page limit. Legacy laptop results without completeness metadata defer closures until a fresh scan.
- Close explicitly inactive SimplifyJobs and vanshb03 listings on a valid snapshot. Missing IDs require confirmation at least 24 hours later; reappearing IDs reset the timer. Skip malformed or unexpectedly small snapshots. Jobright's rolling recent window is excluded because older jobs can disappear while still open. Closed feed copies no longer hide other open copies; direct-board closures remain authoritative.

- Laptop Workday results that remain unavailable for 12 hours after their three-hour freshness window (or missing/invalid for 12 hours) now appear as a nonfatal down source in the Supabase health summary. The pipeline does not open GitHub source-down issues. The laptop runner keeps its ignored `-ResultsDir` compatibility parameter for already-registered tasks; the installer no longer passes it.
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
- `sai_docs/`: context, security audit, optimizations, scraper guide, todo, owner checkout (now kept on the `sai-dev` branch only).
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
- Open until the owner acts: S1 (secrets reachable from branch workflows), S2 (`notion_state.json` publishes a user's Discord ID, name, and application URLs), branch protection. Details: `sai_docs/archive/05-owner-checkout.md` on the [`sai-dev` branch](https://github.com/Internship-Watcher/internship-watcher/tree/sai-dev/sai_docs).
