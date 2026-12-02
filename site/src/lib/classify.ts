// Title-based guesses for fields the pipeline does not store yet (degree level, category),
// plus the small date helpers the feed uses. No imports, so `node --test` can load it directly.

export type Level = "bs" | "grad";

export const CATEGORIES = ["SWE", "ML / AI", "Data", "Quant", "Hardware", "Embedded", "Security", "PM", "IT"] as const;
export type Category = (typeof CATEGORIES)[number];

const GRAD_TITLE = /\b(ph\.?d|doctoral|master'?s|m\.?s\.?|mba|graduate (student|intern))\b/i;
// The same rule for PostgREST `imatch` (Postgres ARE). [[:<:]] and [[:>:]] are word boundaries;
// [.] avoids backslashes, which would need escaping in query strings.
export const GRAD_TITLE_SQL = "[[:<:]](ph[.]?d|doctoral|master'?s|m[.]?s|mba|graduate (student|intern))[[:>:]]";

export function inferLevel(title: string): Level {
  return GRAD_TITLE.test(title) ? "grad" : "bs";
}

// `sql` is matched case-insensitively (imatch); `sqlExact` case-sensitively (match), for "IT".
type Rule = { category: Category; title: RegExp; sql: string[]; sqlExact?: string[]; column: string[] };

// Checked in order; the first title match wins. `sql` must stay free of commas, quotes and backslashes,
// because it is embedded in a PostgREST or() filter.
export const CATEGORY_RULES: Rule[] = [
  { category: "Quant", title: /quant|trading|trader/i, sql: ["quant", "trading", "trader"], column: ["Quant"] },
  { category: "ML / AI", title: /machine learning|\bml\b|\bai\b|deep learning|\bllms?\b/i, sql: ["machine learning", "[[:<:]]ml[[:>:]]", "[[:<:]]ai[[:>:]]", "deep learning", "[[:<:]]llms?[[:>:]]"], column: ["AI/ML/Data"] },
  { category: "Data", title: /data (scien|analy|engineer)/i, sql: ["data scien", "data analy", "data engineer"], column: [] },
  { category: "Embedded", title: /embedded|firmware/i, sql: ["embedded", "firmware"], column: [] },
  { category: "Hardware", title: /hardware|electrical|\basic\b|fpga/i, sql: ["hardware", "electrical", "[[:<:]]asic[[:>:]]", "fpga"], column: ["Hardware"] },
  { category: "Security", title: /security|cyber/i, sql: ["security", "cyber"], column: [] },
  { category: "PM", title: /product manag/i, sql: ["product manag"], column: ["Product"] },
  { category: "IT", title: /\bIT\b|\b[Ii]nformation [Ss]ystems\b|\b[Hh]elp [Dd]esk\b/, sql: ["information systems", "help desk"], sqlExact: ["[[:<:]]IT[[:>:]]"], column: [] },
  { category: "SWE", title: /software|\bswe\b|developer|back.?end|front.?end|full.?stack/i, sql: ["software", "[[:<:]]swe[[:>:]]", "developer", "back.?end", "front.?end", "full.?stack"], column: ["Software"] },
];

const COLUMN_TO_CATEGORY: Record<string, Category> = {};
for (const rule of CATEGORY_RULES) for (const value of rule.column) COLUMN_TO_CATEGORY[value] = rule.category;

/** The title is more specific than the source's coarse category, so it wins; the column is the fallback. */
export function inferCategory(title: string, category: string | null | undefined): Category | null {
  for (const rule of CATEGORY_RULES) if (rule.title.test(title)) return rule.category;
  return category ? COLUMN_TO_CATEGORY[category] ?? null : null;
}

export function isCategory(value: string): value is Category {
  return (CATEGORIES as readonly string[]).includes(value);
}

export function initials(company: string) {
  return company.split(/\s+/).map((word) => word.replace(/[^\p{L}\p{N}]/gu, "")).filter(Boolean).slice(0, 2).map((word) => word[0]).join("").toUpperCase() || "?";
}

export function workMode(location: string): "Remote" | "Hybrid" | null {
  if (/\bremote\b/i.test(location)) return "Remote";
  if (/\bhybrid\b/i.test(location)) return "Hybrid";
  return null;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function ageLabel(firstSeen: string | number, now: number) {
  const elapsed = Math.max(0, now - new Date(firstSeen).getTime());
  if (elapsed < HOUR) return `${Math.max(1, Math.floor(elapsed / MINUTE))}m`;
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)}h`;
  return `${Math.floor(elapsed / DAY)}d`;
}

export const TIME_GROUPS = ["Last hour", "Earlier today", "Yesterday", "This week", "Older"] as const;
export type TimeGroup = (typeof TIME_GROUPS)[number];

function dayNumber(time: number, timeZone: string) {
  const [year, month, day] = new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(time).split("-").map(Number);
  return Date.UTC(year, month - 1, day) / DAY;
}

/** Groups by calendar day in the viewer's time zone, so "Yesterday" means their yesterday. */
export function timeGroup(firstSeen: string | number, now: number, timeZone = "UTC"): TimeGroup {
  const time = new Date(firstSeen).getTime();
  if (now - time < HOUR) return "Last hour";
  const days = dayNumber(now, timeZone) - dayNumber(time, timeZone);
  if (days <= 0) return "Earlier today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "This week";
  return "Older";
}

export function sinceLabel(time: number, now: number) {
  const age = ageLabel(time, now);
  return `${age} ago`;
}
