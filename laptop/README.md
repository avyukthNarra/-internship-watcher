# Windows Workday fetcher

The laptop needs Python, Git, this public code, and the Supabase session-pooler URL for the restricted `workday_laptop` database role. It does not need Discord, Notion, or watcher state secrets.

1. Install Python 3.12 from python.org (enable the Python launcher) and Git for Windows from git-scm.com. Open PowerShell and check `py -3.12 --version` and `git --version`.
2. Clone the watcher and install its dependencies:
   ```powershell
   git clone https://github.com/avyukthNarra/-internship-watcher.git
   py -3.12 -m pip install -r .\-internship-watcher\requirements.txt
   ```
3. Add the session-pooler URL for the restricted `workday_laptop` role as the user environment variable `WORKDAY_DATABASE_URL`. Use Start → **Edit environment variables for your account** → **New**; do not enter the URL in a PowerShell command. The URL has the form `postgresql://workday_laptop.<project-ref>:<password>@<session-pooler-host>:5432/postgres`. Keep the role password private.
4. Set Windows power settings to **never sleep while plugged in** and set closing the lid to **do nothing** on AC. In Dell Power Manager or My Dell, select **Primarily AC Use** for battery charging if available. Keep the laptop plugged in and connected to home Wi-Fi.
5. Test the Supabase write and install the scheduled task (no watcher notification secrets required):
   ```powershell
   cd .\-internship-watcher
   py -3.12 workday_fetch.py --dry-run
   py -3.12 workday_fetch.py --db --workers 1
   .\laptop\run_workday.ps1
   .\laptop\install_task.ps1
   ```
   The task runs every 30 minutes by default. It starts through `conhost --headless` and has a 20-minute limit. After a day or two, if the log shows no 429s or Cloudflare blocks, reinstall with `.\laptop\install_task.ps1 -IntervalMinutes 15`. The allowed interval is 10–60 minutes. A block stops the remaining requests and activates a persistent cooldown; dry runs do not modify that state.

   For a different checkout path, pass `-WatcherDir` to the scripts. Task Scheduler prompts for the Windows account password for running while logged off. Use an account permitted to log on as a batch job.
6. In Task Scheduler, run **InternshipWatcherWorkday** once, inspect Last Run Result and `laptop\workday.log`, and confirm a recent successful Supabase write. Logs rotate at 1 MB with five backups. Run `laptop\uninstall_task.ps1` to remove the task.

Quick connectivity check (a response other than 429/Cloudflare HTML indicates a reachable endpoint; this sends one real search request):
```powershell
Invoke-WebRequest -Method Post -Uri 'https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/jobs' -ContentType 'application/json' -Body '{"appliedFacets":{},"limit":20,"offset":0,"searchText":"intern"}'
```

## Resource use

Each task runs one short Python process at below-normal priority, typically using tens of MB of RAM and a few hundred KB of network traffic (actual use varies with the boards and results). It should have little noticeable effect on gaming.

## Gaming mode

`run_workday.ps1` checks for VALORANT before each run. If it is running, the fetch uses one company at a time at idle priority (about 1–3 minutes); otherwise it fetches 3 companies in parallel at below-normal priority (well under a minute). Edit `$games` in the script to add other games.

## Installing the task without a stored password

Open PowerShell **as administrator** once (over RDP is fine) and run:

```powershell
cd C:\watcher\internship-watcher
powershell -ExecutionPolicy Bypass -File laptop\install_task.ps1 -NoPassword
```

This registers the task with Windows' S4U logon: it runs every 30 minutes whether or not you are signed in, survives reboots, and stores no password. Add `-Disabled` to register it switched off (for example before the database login exists), then enable it later with `Enable-ScheduledTask InternshipWatcherWorkday`.

No admin rights? Use `-LoggedOnOnly` instead of `-NoPassword`: the task runs while you are signed in (an RDP session closed with **Disconnect** stays signed in) and needs no password or elevation, but after a reboot it waits until you sign in again.

## Missed-run alerts (optional)

Workday is skipped quietly when the laptop stops writing, so add a dead-man's switch:

1. Create a free account at healthchecks.io and add a check with **Period 30 minutes** and **Grace 1 hour**.
2. Copy its ping URL (`https://hc-ping.com/<uuid>`). Anyone with the URL can ping it, so keep it out of the repo.
3. On the laptop, add the user environment variable `WORKDAY_HEALTHCHECK_URL` with that URL (Start → "Edit environment variables for your account" → New).

Each run pings `/start`, then the URL on success or `/fail` on error. healthchecks.io emails you when a run fails or when no ping arrives within period plus grace (laptop off, asleep, signed out, or the task broken). A ping that cannot be sent is logged and never fails the run.
