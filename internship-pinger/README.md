# Internship pinger

This Cloudflare Worker runs every 10 minutes. On each tick it dispatches every
configured workflow on `main` and checks that workflow's completed runs for
failures and stale successes. GitHub's own `schedule:` trigger is best effort
(runs have arrived 6–9 hours apart), so this Worker is what keeps them on a
10-minute cadence.

By default it targets both repositories:

| Target | Purpose |
| --- | --- |
| `avyukthNarra/-internship-watcher:pipeline.yml` | Supabase pipeline (website data) |
| `avyukthNarra/internship-watcher-discord:watch.yml` | Legacy Discord bot |

Override the list with the `TARGETS` variable: comma-separated
`owner/repo:workflow.yml` entries. If only the older `REPO` variable is set,
the Worker targets that repository's `watch.yml`, as before. Invalid entries
are skipped and reported. A failure in one target never stops the others, and
every alert line names its target.

Alerts are stateless and use `event.scheduledTime`: only the first normal
scheduled tick in each UTC hour (minutes 00–09) sends a reminder. A continuing
failure therefore gets one reminder per hour under normal cron delivery; a
platform redelivery of the same event can duplicate a reminder because the
worker stores no state. The worker does not claim to remember whether it
already alerted for a particular failure streak.

## Deploy

Install and authenticate Wrangler, then run these commands from this directory:

```sh
wrangler login
wrangler secret put GH_PAT
wrangler secret put DISCORD_WEBHOOK_URL
wrangler deploy
```

`GH_PAT` must be a fine-grained token limited to the target repositories, with
**Actions: Read and write** (to dispatch and read runs) and an expiry date.
`DISCORD_WEBHOOK_URL` is optional; without it, monitoring still runs and logs
that alert delivery was skipped. Delete any old `REPO` variable in the
Cloudflare dashboard (Worker → Settings → Variables), or the defaults above are
replaced by that single repository. No HTTP route is required; the cron trigger in
`wrangler.toml` runs it every ten minutes.

Run the local tests with:

```sh
npm test
```
