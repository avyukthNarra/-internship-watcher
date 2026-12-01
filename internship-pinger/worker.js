const DEFAULT_REPO = "avyukthNarra/-internship-watcher";
const WORKFLOW = "watch.yml";
// Each target is "owner/repo:workflow.yml". GitHub's own cron is best effort (runs arrive
// hours apart), so the worker dispatches every target on its reliable 10-minute schedule.
const DEFAULT_TARGETS = [
  "avyukthNarra/-internship-watcher:pipeline.yml",
  "avyukthNarra/internship-watcher-discord:watch.yml",
];
// Owner, repo and workflow file names; none may start with "." (no path traversal).
const TARGET_PATTERN = /^[A-Za-z0-9-]+\/[A-Za-z0-9_-][A-Za-z0-9_.-]*:[A-Za-z0-9_-][A-Za-z0-9_.-]*\.ya?ml$/;
const RUNS_PER_REQUEST = 10;
const STALE_AFTER_MS = 30 * 60 * 1000;

function githubHeaders(env) {
  return {
    ...(env.GH_PAT ? { Authorization: `Bearer ${env.GH_PAT}` } : {}),
    Accept: "application/vnd.github+json",
    "User-Agent": "internship-watcher-pinger",
  };
}

function isHourlyReminder(scheduledTime) {
  const date = new Date(scheduledTime);
  return !Number.isNaN(date.valueOf()) && date.getUTCMinutes() < 10;
}

function scheduledTimestamp(scheduledTime) {
  const timestamp = new Date(scheduledTime).getTime();
  return Number.isNaN(timestamp) ? Date.now() : timestamp;
}

function timeoutSignal() {
  return globalThis.AbortSignal?.timeout?.(20_000);
}

function runAge(run, now) {
  const timestamp = run.completed_at || run.updated_at || run.created_at;
  const parsed = Date.parse(timestamp || "");
  return Number.isNaN(parsed) ? null : Math.max(0, now - parsed);
}

function failureStreak(runs) {
  let count = 0;
  for (const run of runs) {
    if (run.conclusion === "success") break;
    count += 1;
  }
  return count;
}

function parseTargets(env) {
  // TARGETS (comma-separated) wins; a lone legacy REPO keeps dispatching its watch.yml.
  const raw = env.TARGETS ? env.TARGETS.split(",")
    : env.REPO ? [`${env.REPO}:${WORKFLOW}`] : DEFAULT_TARGETS;
  const targets = [];
  const invalid = [];
  for (const entry of raw.map((value) => value.trim()).filter(Boolean)) {
    if (!TARGET_PATTERN.test(entry)) {
      invalid.push(entry);
      continue;
    }
    const [repo, workflow] = entry.split(":");
    targets.push({ repo, workflow, label: `${repo.split("/")[1]}/${workflow}` });
  }
  return { targets, invalid };
}

async function requestRuns(target, headers) {
  const { repo, workflow } = target;
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/runs?status=completed&branch=main&per_page=${RUNS_PER_REQUEST}`;
  let response;
  try {
    response = await fetch(url, { headers, signal: timeoutSignal() });
  } catch (error) {
    return { error: `could not read workflow runs (${errorMessage(error)})` };
  }
  if (!response.ok) {
    return { error: `workflow run lookup failed (HTTP ${response.status})` };
  }
  let payload;
  try {
    payload = await response.json();
  } catch (error) {
    return { error: `workflow run lookup returned invalid JSON (${errorMessage(error)})` };
  }
  if (!Array.isArray(payload.workflow_runs)) {
    return { error: "workflow run lookup returned no workflow_runs array" };
  }
  return { runs: payload.workflow_runs };
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error);
}

async function dispatchWorkflow(target, headers) {
  const { repo, workflow } = target;
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`;
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ ref: "main" }),
      signal: timeoutSignal(),
    });
    if (!response.ok) {
      return `workflow dispatch failed (HTTP ${response.status})`;
    }
    return null;
  } catch (error) {
    return `workflow dispatch failed (${errorMessage(error)})`;
  }
}

async function deliverAlert(env, content) {
  if (!env.DISCORD_WEBHOOK_URL) {
    console.log("alert delivery skipped: DISCORD_WEBHOOK_URL is not configured");
    return false;
  }
  try {
    const response = await fetch(env.DISCORD_WEBHOOK_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, allowed_mentions: { parse: [] } }),
      signal: timeoutSignal(),
    });
    if (!response.ok) {
      console.log("alert delivery failed:", response.status);
      return false;
    }
    return true;
  } catch (error) {
    console.log("alert delivery failed:", errorMessage(error));
    return false;
  }
}

async function checkTarget(target, headers, now) {
  const problems = [];
  const name = `**${target.label}**`;
  const dispatchProblem = await dispatchWorkflow(target, headers);
  if (dispatchProblem) problems.push(`⚠️ ${name}: ${dispatchProblem}.`);

  const result = await requestRuns(target, headers);
  if (result.error) {
    problems.push(`⚠️ ${name}: ${result.error}.`);
  } else if (result.runs.length === 0) {
    problems.push(`⚠️ ${name}: no completed runs were found.`);
  } else {
    const [latest] = result.runs;
    const streak = failureStreak(result.runs);
    if (streak > 0) {
      problems.push(`⚠️ ${name}: ${streak} consecutive completed run(s) ` +
        `are not successful — ${latest.conclusion} — ${latest.html_url || "(no URL)"}.`);
    } else {
      const age = runAge(latest, now);
      if (age !== null && age > STALE_AFTER_MS) {
        problems.push(`⚠️ ${name}: latest successful run is ` +
          `${Math.round(age / 60000)} minutes old — ${latest.html_url || "(no URL)"}.`);
      }
    }
  }
  return problems;
}

export async function runScheduled(event, env = {}) {
  const headers = githubHeaders(env);
  const reminder = isHourlyReminder(event?.scheduledTime ?? new Date().toISOString());
  const now = scheduledTimestamp(event?.scheduledTime ?? Date.now());
  const { targets, invalid } = parseTargets(env);
  const problems = invalid.map((entry) => `⚠️ **internship-pinger**: ignoring invalid target "${entry}".`);
  if (!targets.length) problems.push("⚠️ **internship-pinger**: no valid targets are configured.");

  // One target failing never stops the others from being dispatched and checked.
  const results = await Promise.all(targets.map((target) => checkTarget(target, headers, now)));
  for (const targetProblems of results) problems.push(...targetProblems);

  if (problems.length && reminder) {
    await deliverAlert(env, problems.join("\n"));
  }
  return { reminder, problems, targets: targets.map((target) => target.label) };
}

export { DEFAULT_REPO, DEFAULT_TARGETS, WORKFLOW, STALE_AFTER_MS, isHourlyReminder, failureStreak, parseTargets };

export default {
  async scheduled(event, env, ctx) {
    const work = runScheduled(event, env);
    if (ctx?.waitUntil) ctx.waitUntil(work);
    else await work;
  },
};
