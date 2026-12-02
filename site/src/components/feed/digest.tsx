import Link from "next/link";
import { initials } from "@/lib/classify";
import { feedHref, type DigestEntry, type FeedFilters } from "@/lib/feed";

const MAX_CHIPS = 12;

export function Digest({ entries, total, filters, signedIn, sinceVisit, loginHref }: { entries: DigestEntry[]; total: number; filters: FeedFilters; signedIn: boolean; sinceVisit: boolean; loginHref: string }) {
  if (!total) return null;
  const shown = entries.slice(0, MAX_CHIPS);
  const label = `${total.toLocaleString("en-US")} new ${total === 1 ? "role" : "roles"} ${sinceVisit ? "since your last visit" : "in the last 24 hours"}`;
  return <section className="panel digest" aria-label="New roles at your companies">
    <div className="digest-head">
      <div><strong>{signedIn ? "Your companies" : "Top companies"}</strong> <span className="muted">· {label}</span></div>
      {signedIn ? <Link href="/settings#companies">Edit your companies</Link> : <Link href={loginHref}>Sign in to choose your companies</Link>}
    </div>
    <div className="digest-chips">
      {shown.map((entry) => <Link key={entry.name} className="digest-chip" href={feedHref({ ...filters, company: entry.name, top: false })} aria-label={`${entry.name}: ${entry.count} new`}>
        <span className="logo-tile" aria-hidden="true">{initials(entry.name)}</span>{entry.name} <span className="plus">+{entry.count}</span>
      </Link>)}
      {entries.length > MAX_CHIPS && <Link className="digest-chip" href={feedHref(filters, { top: true })} style={{ paddingLeft: 10 }}><span className="muted">+{entries.length - MAX_CHIPS} more companies</span></Link>}
    </div>
  </section>;
}
