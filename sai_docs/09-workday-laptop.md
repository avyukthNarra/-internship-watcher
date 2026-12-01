# Workday laptop handoff

## Supabase setup

GitHub runners are blocked by Workday's Cloudflare, so the Windows laptop fetches the Workday boards from a home network and writes the validated results to one row in Supabase (`public.workday_results`). `pipeline.py` reads that row when `config.json` sets `"workday_source": "laptop"` (it does), accepts it only if it is less than three hours old, and otherwise skips Workday quietly (no source-down issue). No workflow change, results repo or deploy key is needed.

Setup:
1. Apply `supabase/migrations/20261129000000_workday_results.sql` (table + restricted `workday_laptop` login that can only read and write that table).
2. Set the login's password out of band, never in git: `alter role workday_laptop password '<random 32+ chars>';`
3. On the laptop, add the session-pooler URL for that login as the user environment variable `WORKDAY_DATABASE_URL` through Start → **Edit environment variables for your account** → **New**. Do not set it with a PowerShell command. Keep the role password out of git.
4. Test with `py -3.12 workday_fetch.py --db --workers 1`, then install the scheduled task (`laptop\install_task.ps1`). `run_workday.ps1` always runs `--db` and stops with an error if `WORKDAY_DATABASE_URL` is not set. The task starts via `conhost --headless` and has a 20-minute limit.

After a block, the laptop stops requesting Workday and backs off for at least 30 minutes, doubling consecutive cooldowns up to six hours and honoring longer Retry-After values. If the Supabase row is missing, malformed, or stale, Workday is skipped with informational health status and no source-down alert. If the laptop is off or a board fetch fails, those boards are skipped; aggregate feeds still cover most postings. Check the laptop log, scheduled task, network, and recent successful Supabase write.

A board that reaches its page cap does not close unseen Workday jobs on that scan. If it consistently hits the cap, its jobs will never close through that board; raise its laptop `max_pages` in `config.json` (up to 10) so scans can complete. Direct scans remain limited to two pages.

The legacy Discord bot (`internship-watcher-discord`) is a separate application and does not use this pipeline's Supabase Workday results.
