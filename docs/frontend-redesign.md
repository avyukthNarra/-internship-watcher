# INTRN frontend redesign

The website in `site/` is redesigned to match the Claude Design canvas ([Feed · desktop and Feed · mobile](https://claude.ai/artifact/PCoqZhFwZSysj9e14vyZu4), Cream + ember palette, INTRN brand). This document covers what changed, what was decided along the way, what is still open, and how it was checked.

The work covers phases 1–4 of the build spec: tokens and app shell, feed, tracker, and settings and login. Phases 5 (database columns) and 6 (browser push) need the owner's approval first and are not included.

## What a visitor sees

- **One job: show what's new now.** Signed-out visitors land directly on the feed and sign in only to save or track.
- **Dark by default.** A moon / sun toggle in the header switches to the cream light theme. The choice is stored in a `theme` cookie and applied on the server, so the page never flashes.
- **Brand.** The INTRN ticker mark and wordmark. The name lives in one constant, `BRAND` in `site/src/lib/brand.ts`, because domains and trademarks are not checked yet.
- **Desktop.** Top nav: Feed, plus Tracker and Settings when signed in, then the theme toggle, then Sign in or an account menu with Sign out.
- **Mobile (< 720px).** A slim header (mark, theme toggle, search button) and a fixed bottom tab bar.

### Feed (`/`)

1. **Degree tabs.** Undergrad (BS) and Grad (MS / PhD) with live counts, and the total for the posted window. The tab is stored in the URL (`?level=grad`).
2. **Filter bar.**
   - A search box. Each word must match the company, title or location. "Summer 2027"-style words become a term filter. Full state names also match the abbreviation ("texas" finds "Austin, TX"). "ml", "ai", "swe" and "pm" match their spelled-out forms.
   - Chips with popovers: Category (multi-select), Posted (1h / 24h / 3d / 7d / 45d), Term, and Location (with a Remote toggle).
   - A "★ Your companies only" toggle.
   - On mobile the chips scroll in one row, and the search box opens from the header button.
3. **Digest.** "Your companies · N new roles since your last visit": one chip per company with a `+N` count, each linking to `?company=…`. Signed-out visitors see the default top-company list and a sign-in link. The box is hidden when there is nothing new.
4. **Time groups.** Last hour, Earlier today, Yesterday, This week and Older, grouped in the viewer's own time zone.
5. **Since-last-visit divider.** "↑ N new since your last visit · 4h ago" sits after the last new row, splitting a group when it has to.
6. **Rows.** Dense rows, not cards. The whole row opens the posting in a new tab (stretched link), and Save and Applied buttons are always visible.
   - Meta: location, term tag, category tag and age ("24m").
   - "+N more at Company" links to that company's roles.
   - Rows from your companies get a warm background and a ★.
   - Signed-in users can ★ or un-★ a company inline.
   - The raw source (jobright, vanshb03…) and the "New today" badge are gone.
7. **Paging.** "Load 50 more" appends rows into the right groups.
8. **States.** Empty, loading (8 skeleton rows) and error, all in plain language.

### Tracker (`/tracker`)

A dense table:

- Status filter chips with counts.
- Sortable columns, each header button marked with ↑ / ↓.
- A pill-styled status select, colored by status.
- Mono dates.
- Overdue follow-ups in ember.
- Inline notes that save on blur.
- A history popover.
- CSV export, which still escapes formulas.

On mobile each row becomes a stacked block with no horizontal scroll.

### Settings (`/settings`)

One page with three sections, all auto-saved with a "Saving… / Saved" status.

1. **Profile and alerts.** Display name, Discord connect (or "Connected as @name"), the Discord DM toggle, a disabled "Browser notifications" toggle marked "Coming soon", and sign out.
2. **What you're looking for.** Chip pickers for roles, locations, terms and excluded roles; category toggles; "Include roles with no listed term"; and the follow-up interval.
3. **Your companies** (`#companies`).
   - Preset switches: Big Tech, Quant, AI labs and Texas, from a temporary static map in `site/src/lib/company-tiers.ts`.
   - A searchable list of your companies with Remove.
   - "Add a company" with type-ahead from companies seen in jobs.
   - Reset to default.

### Login (`/login`)

A centered card with the mark, "Continue with Discord" (ember) and "Continue with Google".

## Decisions and deviations from the spec

- **Fields that don't exist yet are simply not shown:** pay, work mode, class year, sponsorship and the description snippet. This follows the spec's rule that unknown fields never leave an empty slot. The snippet line appears only for "+N more at Company".
- **Degree level and category are inferred from the title** (`site/src/lib/classify.ts`, unit-tested), and the same rules are pushed into SQL as PostgREST `imatch` filters. Filters, counts and Load more therefore agree.
  - The category filter is a superset: a "Machine Learning Software Engineer" title matches both SWE and ML / AI, but its tag shows the first rule that matches.
  - Feed placeholders such as `N/A` in `terms` are not shown as tags.
- **"Since your last visit" uses cookies for now, for everyone.**
  - `intrn_lv` holds the last visit and `intrn_lv_s` holds a 30-minute session baseline, so the divider stays put while you filter.
  - `profiles.last_feed_visit_at` doesn't exist until Phase 5, and cookies let the server draw the divider with no flash.
  - The visit is recorded after 10 seconds on the page, or when the tab is hidden.
- **Grouping uses the time zone in `intrn_tz`.** The browser writes the cookie on the first visit and the page refreshes once.
- **Company names are matched case-insensitively everywhere in the UI.** `default_top_companies` contains case duplicates (`airbnb` / `Airbnb`), and the `user_top_companies` view compares exactly. So removing or un-starring a company writes a `remove` override for every spelling. The real fix is the Phase 5 cleanup: `lower()` in the view and deduping the config sync.
- **The theme toggle is also shown on mobile,** at 44px, so phone users can switch themes.
- **Un-saving.** Clicking "Saved ✓" on a row that is only saved removes it from the tracker. Once a role is applied, the feed won't undo it; that's done in the tracker.
- **Shared filter code.** The feed's filters live in `site/src/lib/feed.ts` and are shared by the server render and the client's Load more.

## Not included (needs the owner)

- **Phase 5, the data migration:**
  - the `pay_*`, `degree_level`, `work_mode`, `sponsorship`, `class_year` and `snippet` columns;
  - `profiles.last_feed_visit_at`;
  - the `company_tiers`, `user_company_tiers` and `push_subscriptions` tables;
  - the `feed_jobs` and `top_jobs` updates;
  - pipeline extraction of descriptions and pay.

  The UI is ready to show these fields as soon as they exist.
- **Phase 6:** browser push (service worker, VAPID keys, sender).
- **Sign-in in Supabase:** turning on the Discord and Google providers, and deploying on Vercel. Both are unchanged from `HANDOFF.md`.

## How it was checked

- `npm run lint`, `npx tsc --noEmit` and `npm run build` pass.
- `npm test` runs `node --test src/lib/*.test.ts`, which covers the classifier, ages and time groups.
- The feed was clicked through against live Supabase data at desktop (1440px) and phone widths, in dark and light themes:
  - tabs, every filter chip, the placeholder search `ml intern texas summer 2027`, and Load more (50 → 100 rows);
  - the popover Escape and outside-click handling;
  - the signed-out redirects from `/tracker` and `/settings` to `/login`.
- Every PostgREST filter the feed builds (degree regex, category ORs, case-insensitive company lists, search ORs) was checked against the live database.
- Sign-in is not turned on yet, so the signed-in pages were checked at the database level instead. In one transaction that was rolled back, a throwaway user under row-level security ran:
  - save, applied and status change (`applied_at`, follow-up and `user_job_events` written);
  - un-save;
  - hiding every spelling of a default company and adding a new one;
  - a settings auto-save.

  All of them passed.
- Gemini also reviewed the feed code. All ten of its findings were fixed: hostile `q`, `posted` and cookie values crashed the page; `javascript:` posting links; punctuation lost from the location and company filters; the IT filter matching the word "it"; and a keyboard issue in the popovers.
- Work was split across agents:
  - Claude: tokens, shell, feed and integration.
  - Codex: the tracker rewrite.
  - Gemini (Antigravity): settings, login and a code review of the feed.

  Claude reviewed both delegates' code and fixed the case-spelling bug in Settings.

## Running it

```sh
cd site
cp .env.example .env.local   # public Supabase URL and anon key
npm ci
npm run dev                  # http://localhost:3000
npm test && npm run lint && npm run build
```

## Follow-ups

1. Turn on sign-in, then click through Tracker and Settings signed in, on both a phone and a desktop.
2. Phase 5 migration (owner approval), then fill in pay, snippet and the other details from the pipeline.
3. Known data issues that now show up more:
   - duplicate postings across feeds (for example the two "Genmab · US CORE Graduate Intern" rows);
   - `user_jobs` pointing at a copy the feed no longer shows (`HANDOFF.md`, known issue 1).
