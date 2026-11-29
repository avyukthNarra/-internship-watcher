# Workday laptop handoff

## Recommended: Supabase mode

GitHub runners are blocked by Workday's Cloudflare, so the Windows laptop fetches the Workday boards from a home network and writes the validated results to one row in Supabase (`public.workday_results`). `pipeline.py` reads that row when `config.json` sets `"workday_source": "laptop"` (it does), accepts it only if it is less than three hours old, and otherwise skips Workday quietly (no source-down issue). No workflow change, results repo or deploy key is needed.

Setup:
1. Apply `supabase/migrations/20261129000000_workday_results.sql` (table + restricted `workday_laptop` login that can only read and write that table).
2. Set the login's password out of band, never in git: `alter role workday_laptop password '<random 32+ chars>';`
3. On the laptop, store the session-pooler URL for that login as a user environment variable (PowerShell):
   `[Environment]::SetEnvironmentVariable('WORKDAY_DATABASE_URL', 'postgresql://workday_laptop.mkphndqkihjanumsyrli:<password>@aws-1-us-east-1.pooler.supabase.com:5432/postgres', 'User')`
4. Test: `py -3.12 workday_fetch.py --db --workers 1`, then install the scheduled task (`laptop\install_task.ps1`). `run_workday.ps1` uses `--db` automatically when `WORKDAY_DATABASE_URL` is set.

## Alternative: private results repo (git)

The Windows laptop fetches configured Workday boards on the home network every 30 minutes by default, searches five pages per board (ten for NVIDIA), and pushes a validated `workday_jobs.json` to a separate private repository. A changed result is committed immediately; unchanged results get a heartbeat every two hours. The watcher accepts results less than three hours old. All other sources still run. The laptop holds only a results-repository write deploy key, never Discord or Notion credentials. No self-hosted runner is used.

The owner must create a private `internship-watcher-workday` repository (or choose another name), initialize its default branch, add the laptop's public deploy key with write access, create a separate read-only deploy key for Actions, and add that private key as the `WORKDAY_DEPLOY_KEY` secret in the watcher repository’s `production` GitHub environment. Follow `laptop/README.md`, then approve the workflow PR. Deploy keys cannot be shared between GitHub repositories; use separate key pairs.

Proposed `.github/workflows/pipeline.yml` change (the Supabase pipeline; `watch.yml` now lives only in the legacy Discord repo). Replace `OWNER` and the repo name, and insert after `actions/checkout`, before "Sync jobs to Supabase":

```yaml
      - name: Checkout private Workday results
        uses: actions/checkout@v7
        continue-on-error: true
        with:
          repository: OWNER/internship-watcher-workday
          ssh-key: ${{ secrets.WORKDAY_DEPLOY_KEY }}
          path: workday-results
          persist-credentials: false
```

Add this environment variable to the "Sync jobs to Supabase" step's `env` mapping, next to `DATABASE_URL`:

```yaml
          WORKDAY_RESULTS: ${{ github.workspace }}/workday-results/workday_jobs.json
```

After a block, the laptop stops requesting Workday and backs off for at least 30 minutes, doubling consecutive cooldowns up to six hours and honoring longer Retry-After values. If checkout fails, the file is missing, malformed, or stale, Workday is skipped with informational health status and no source-down alert. If the laptop is off or a board fetch fails, those boards are skipped; aggregate feeds still cover most postings. Check the laptop log, scheduled task, network, deploy keys, and private repo commit time. Git push failures retry with rebase; a conflict needs manual resolution.

The legacy Discord bot (`internship-watcher-discord`) runs its own copy of the watcher. It only gets laptop Workday results if the same checkout step and `WORKDAY_RESULTS` are added to its `watch.yml` and its code is updated to this version.
