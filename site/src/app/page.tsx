import Link from "next/link";
import { cookies } from "next/headers";
import { createClient } from "@/lib/supabase/server";
import { DEFAULT_FILTERS, feedHref, fetchCounts, fetchDigest, fetchFeedPage, fetchTopCompanies, hasActiveFilters, parseFilters } from "@/lib/feed";
import { DegreeTabs } from "@/components/feed/degree-tabs";
import { FilterBar } from "@/components/feed/filter-bar";
import { Digest } from "@/components/feed/digest";
import { FeedList } from "@/components/feed/feed-list";
import { VisitTracker } from "@/components/feed/visit-tracker";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function validTimeZone(raw: string | undefined) {
  if (!raw) return null;
  try {
    const value = decodeURIComponent(raw);
    new Intl.DateTimeFormat("en-US", { timeZone: value });
    return value;
  } catch { return null; }
}

export default async function Home({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const jar = await cookies();
  const tz = validTimeZone(jar.get("intrn_tz")?.value) ?? "UTC";
  const visitCookie = jar.get("intrn_lv_s")?.value ?? jar.get("intrn_lv")?.value;
  const lastVisitValue = Number(visitCookie);
  const now = Date.now();
  // Client-written cookie: ignore anything that isn't a past timestamp.
  const lastVisit = Number.isFinite(lastVisitValue) && lastVisitValue > 0 && lastVisitValue <= now ? lastVisitValue : null;

  const supabase = await createClient();
  const { data: { user }, error: authError } = await supabase.auth.getUser();
  // A signed-out visitor has no session; getUser() reports that as AuthSessionMissingError. Only real auth failures are errors.
  const sessionError = authError && authError.name !== "AuthSessionMissingError";
  const userId = user?.id ?? null;
  const topCompanies = await fetchTopCompanies(supabase, userId);
  const ctx = { now, topCompanies };
  const [page, counts, digest] = await Promise.all([
    fetchFeedPage(supabase, filters, { ...ctx, userId, offset: 0 }),
    fetchCounts(supabase, filters, { ...ctx, lastVisit }),
    fetchDigest(supabase, { ...ctx, since: lastVisit ?? now - 86_400_000 }),
  ]);
  const error = sessionError ? "We couldn’t verify your session. Refresh the page and try again." : page.error;
  const loginHref = `/login?next=${encodeURIComponent(feedHref(filters))}`;
  const total = counts.failed ? page.rows.length : counts[filters.level];

  return <div className="container page">
    <DegreeTabs filters={filters} bs={counts.bs} grad={counts.grad} />
    <FilterBar key={`${filters.q}|${filters.loc}`} filters={filters} openSearch={params.search === "1"} />
    <Digest entries={digest.companies} total={digest.total} filters={filters} signedIn={Boolean(user)} sinceVisit={Boolean(lastVisit)} loginHref={loginHref} />
    {error
      ? <section className="panel feed-empty" role="alert"><h2>Something went wrong</h2><p>{error}</p><Link className="btn btn-primary" href={feedHref(filters)}>Try again</Link></section>
      : page.rows.length === 0
        ? <section className="panel feed-empty"><h2>No roles match these filters</h2><p>Try a longer posted window or fewer categories.</p>{hasActiveFilters(filters) && <Link className="btn" href={feedHref(DEFAULT_FILTERS, { level: filters.level })}>Clear filters</Link>}</section>
        : <FeedList key={`${feedHref(filters)}|${now}`} initialRows={page.rows} filters={filters} total={total} userId={userId} topCompanies={topCompanies} now={now} tz={tz} lastVisit={lastVisit} newCount={counts.newSince} loginHref={loginHref} />}
    <VisitTracker serverTz={tz} />
  </div>;
}
