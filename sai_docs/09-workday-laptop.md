# Workday laptop handoff

## Supabase setup

GitHub runners are blocked by Workday's Cloudflare, so the Windows laptop fetches the Workday boards from a home network and writes the validated results to one row in Supabase (`public.workday_results`). `pipeline.py` reads that row when `config.json` sets `"workday_source": "laptop"` (it does), accepts it only if it is less than three hours old, and otherwise skips Workday quietly at first. If a row remains stale for 12 hours beyond that freshness window, or results remain missing or invalid for 12 hours, the Supabase health summary reports `workday:laptop-results` as down. This health alert does not make scheduled runs fail. The current pipeline records source health in Supabase and logs the summary; it does not open GitHub source-down issues. No workflow change, results repo or deploy key is needed.

Setup:
1. Apply `supabase/migrations/20261129000000_workday_results.sql` (table + restricted `workday_laptop` login that can only read and write that table).
2. Set the login's password out of band, never in git: `alter role workday_laptop password '<random 32+ chars>';`
3. On the laptop, add the session-pooler URL for that login as the user environment variable `WORKDAY_DATABASE_URL` through Start → **Edit environment variables for your account** → **New**. Do not set it with a PowerShell command. Keep the role password out of git.
4. Test with `py -3.12 workday_fetch.py --db --workers 1`, then install the scheduled task (`laptop\install_task.ps1`). `run_workday.ps1` always runs `--db` and stops with an error if `WORKDAY_DATABASE_URL` is not set. The task starts via `conhost --headless` and has a 20-minute limit.

After a block, the laptop stops requesting Workday and backs off for at least 30 minutes, doubling consecutive cooldowns up to six hours and honoring longer Retry-After values. Short laptop gaps remain informational skips. If the Supabase row is missing, malformed, or stale beyond the thresholds above, check the laptop log, scheduled task, network, and recent successful Supabase write. If a board fetch fails, that board is skipped; aggregate feeds still cover most postings.

`laptop/run_workday.ps1` retains its ignored `-ResultsDir` parameter for compatibility with already-registered scheduled tasks that may still pass it. `laptop/install_task.ps1` no longer passes the parameter; re-register an older task before removing it.

The legacy Discord bot (`internship-watcher-discord`) is a separate application and does not use this pipeline's Supabase Workday results.
