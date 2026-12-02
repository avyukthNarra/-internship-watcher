"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CATEGORIES } from "@/lib/classify";
import { COMPANY_TIERS, type CompanyTier } from "@/lib/company-tiers";
import { createClient } from "@/lib/supabase/client";
import { ChipInput } from "@/components/settings/chip-input";
import { CompanyPresets } from "@/components/settings/company-presets";
import { CompanyList, type EffectiveCompany } from "@/components/settings/company-list";

type Preferences = {
  roles: string[];
  locations: string[];
  terms: string[];
  exclude_roles: string[];
  categories: string[];
  keep_unknown_terms: boolean;
  only_top_companies: boolean;
  follow_up_days: number;
};

type Profile = {
  display_name: string | null;
  notify_dm: boolean;
  notify_email: boolean;
  discord_user_id: string | null;
};

type Override = {
  company: string;
  action: "add" | "remove";
};

type SaveState = "idle" | "saving" | "saved" | "error";

const TERM_SUGGESTIONS = ["Summer 2027", "Fall 2027", "Spring 2027", "Winter 2027"] as const;
const SAVE_ERROR_MSG = "Couldn’t save your changes. Check your connection and try again.";

const emptyPrefs: Preferences = {
  roles: [],
  locations: [],
  terms: [],
  exclude_roles: [],
  categories: [],
  keep_unknown_terms: true,
  only_top_companies: true,
  follow_up_days: 14,
};

const emptyProfile: Profile = {
  display_name: "",
  notify_dm: false,
  notify_email: false,
  discord_user_id: null,
};

function extractDiscordStatus(
  identities: Array<{ provider?: string; identity_data?: Record<string, unknown> }> | undefined,
  discordUserId: string | null,
): { connected: boolean; label: string } {
  const discord = identities?.find((id) => id.provider === "discord");
  if (!discord && !discordUserId) {
    return { connected: false, label: "" };
  }
  const data = discord?.identity_data ?? {};
  const rawName = data.user_name ?? data.full_name ?? data.name;
  if (typeof rawName === "string" && rawName.trim()) {
    return { connected: true, label: `Connected as @${rawName.trim().replace(/^@/, "")}` };
  }
  return { connected: true, label: "Connected" };
}

function clampFollowUpDays(value: number): number {
  if (!Number.isFinite(value)) return 14;
  return Math.max(0, Math.min(365, Math.round(value)));
}

function StatusText({ state }: { state: SaveState }) {
  if (state === "saving") {
    return (
      <span className="st-save-status" role="status">
        Saving…
      </span>
    );
  }
  if (state === "saved") {
    return (
      <span className="st-save-status" data-state="saved" role="status">
        Saved
      </span>
    );
  }
  if (state === "error") {
    return (
      <span className="st-save-status" data-state="error" role="alert">
        {SAVE_ERROR_MSG}
      </span>
    );
  }
  return <span className="st-save-status" aria-hidden="true" />;
}

export function SettingsPage({ userId, email }: { userId: string; email: string }) {
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [prefs, setPrefs] = useState<Preferences>(emptyPrefs);
  const [followUpText, setFollowUpText] = useState("14");
  const [defaults, setDefaults] = useState<string[]>([]);
  const [overrides, setOverrides] = useState<Override[]>([]);
  const [discordStatus, setDiscordStatus] = useState<{ connected: boolean; label: string }>({
    connected: false,
    label: "",
  });

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [profileState, setProfileState] = useState<SaveState>("idle");
  const [prefsState, setPrefsState] = useState<SaveState>("idle");
  const [companiesState, setCompaniesState] = useState<SaveState>("idle");
  const [companiesBusy, setCompaniesBusy] = useState(false);
  const [accountError, setAccountError] = useState("");

  const profileRef = useRef<Profile>(emptyProfile);
  const prefsRef = useRef<Preferences>(emptyPrefs);
  const profileTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prefsTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const profileSeqRef = useRef(0);
  const prefsSeqRef = useRef(0);

  const router = useRouter();

  useEffect(() => {
    let active = true;
    async function load() {
      const supabase = createClient();
      try {
        const [p, f, d, o, authRes] = await Promise.all([
          supabase
            .from("profiles")
            .select("display_name,notify_dm,notify_email,discord_user_id")
            .eq("user_id", userId)
            .single(),
          supabase
            .from("user_preferences")
            .select(
              "roles,locations,terms,exclude_roles,categories,keep_unknown_terms,only_top_companies,follow_up_days",
            )
            .eq("user_id", userId)
            .single(),
          supabase.from("default_top_companies").select("name").order("name").limit(1000),
          supabase
            .from("user_top_company_overrides")
            .select("company,action")
            .eq("user_id", userId)
            .limit(1000),
          supabase.auth.getUser(),
        ]);
        if (!active) return;

        const failures = [p.error, f.error, d.error, o.error].filter((item) => item !== null);
        if (failures.length) {
          console.error("Failed to load settings", failures);
          setLoadError("Couldn’t load your settings. Check your connection and try again.");
          return;
        }
        if (!p.data || !f.data) {
          setLoadError("Your profile or preferences are missing. Refresh the page or sign in again.");
          return;
        }

        profileRef.current = p.data;
        prefsRef.current = f.data;
        setProfile(p.data);
        setPrefs(f.data);
        setFollowUpText(String(clampFollowUpDays(f.data.follow_up_days)));
        setDefaults((d.data ?? []).map((item) => item.name));
        setOverrides(o.data ?? []);
        setDiscordStatus(
          extractDiscordStatus(authRes.data.user?.identities, p.data.discord_user_id),
        );
      } catch (err) {
        if (!active) return;
        console.error("Failed to load settings", err);
        setLoadError("Couldn’t load your settings. Check your connection and try again.");
      } finally {
        if (active) setLoading(false);
      }
    }

    void load();
    return () => {
      active = false;
      if (profileTimerRef.current) clearTimeout(profileTimerRef.current);
      if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);
    };
  }, [userId]);

  function scheduleProfileSave(nextProfile: Profile) {
    if (loading || loadError) return;
    profileSeqRef.current += 1;
    const seq = profileSeqRef.current;
    setProfileState("saving");
    if (profileTimerRef.current) clearTimeout(profileTimerRef.current);

    profileTimerRef.current = setTimeout(async () => {
      try {
        const { data, error } = await createClient()
          .from("profiles")
          .update({
            display_name: nextProfile.display_name?.trim() ? nextProfile.display_name : null,
            notify_dm: nextProfile.notify_dm,
            notify_email: nextProfile.notify_email,
          })
          .eq("user_id", userId)
          .select("user_id");
        if (seq !== profileSeqRef.current) return;
        if (error || !data?.length) {
          console.error("Failed to save profile", error);
          setProfileState("error");
          return;
        }
        setProfileState("saved");
      } catch (err) {
        if (seq !== profileSeqRef.current) return;
        console.error("Failed to save profile", err);
        setProfileState("error");
      }
    }, 800);
  }

  function schedulePrefsSave(nextPrefs: Preferences) {
    if (loading || loadError) return;
    prefsSeqRef.current += 1;
    const seq = prefsSeqRef.current;
    setPrefsState("saving");
    if (prefsTimerRef.current) clearTimeout(prefsTimerRef.current);

    const payload: Preferences = {
      ...nextPrefs,
      follow_up_days: clampFollowUpDays(nextPrefs.follow_up_days),
    };

    prefsTimerRef.current = setTimeout(async () => {
      try {
        const { data, error } = await createClient()
          .from("user_preferences")
          .update(payload)
          .eq("user_id", userId)
          .select("user_id");
        if (seq !== prefsSeqRef.current) return;
        if (error || !data?.length) {
          console.error("Failed to save preferences", error);
          setPrefsState("error");
          return;
        }
        setPrefsState("saved");
      } catch (err) {
        if (seq !== prefsSeqRef.current) return;
        console.error("Failed to save preferences", err);
        setPrefsState("error");
      }
    }, 800);
  }

  function updateProfile(patch: Partial<Profile>) {
    const next = { ...profileRef.current, ...patch };
    profileRef.current = next;
    setProfile(next);
    scheduleProfileSave(next);
  }

  function updatePrefs(patch: Partial<Preferences>) {
    const next = { ...prefsRef.current, ...patch };
    prefsRef.current = next;
    setPrefs(next);
    schedulePrefsSave(next);
  }

  function toggleCategory(category: string) {
    const current = prefsRef.current.categories;
    const exists = current.includes(category);
    const next = exists ? current.filter((c) => c !== category) : [...current, category];
    updatePrefs({ categories: next });
  }

  async function connectDiscord() {
    setAccountError("");
    const { error } = await createClient().auth.linkIdentity({
      provider: "discord",
      options: { redirectTo: `${window.location.origin}/auth/callback?next=/settings` },
    });
    if (error) {
      console.error("Failed to link Discord", error);
      setAccountError("Couldn’t connect Discord right now. Please try again.");
    }
  }

  async function signOut() {
    setAccountError("");
    const { error } = await createClient().auth.signOut();
    if (error) {
      console.error("Failed to sign out", error);
      setAccountError("Couldn’t sign out right now. Please try again.");
      return;
    }
    router.push("/");
    router.refresh();
  }

  const defaultByLower = useMemo(() => {
    const map = new Map<string, string>();
    for (const d of defaults) {
      const lower = d.toLowerCase();
      if (!map.has(lower)) map.set(lower, d);
    }
    return map;
  }, [defaults]);

  // default_top_companies holds some names in several cases ("airbnb", "Airbnb") and user_top_companies
  // compares exactly, so hiding a default has to hide every spelling of it.
  const defaultSpellings = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const d of defaults) map.set(d.toLowerCase(), [...(map.get(d.toLowerCase()) ?? []), d]);
    return map;
  }, [defaults]);

  const effectiveCompanies = useMemo<EffectiveCompany[]>(() => {
    const removedLower = new Set(
      overrides.filter((o) => o.action === "remove").map((o) => o.company.toLowerCase()),
    );
    const map = new Map<string, EffectiveCompany>();
    for (const [lower, name] of defaultByLower) {
      if (!removedLower.has(lower)) {
        map.set(lower, { name, isDefault: true, isAdded: false });
      }
    }
    for (const o of overrides) {
      if (o.action !== "add") continue;
      const lower = o.company.toLowerCase();
      if (!map.has(lower)) {
        const canonicalDefault = defaultByLower.get(lower);
        map.set(lower, {
          name: canonicalDefault ?? o.company,
          isDefault: Boolean(canonicalDefault),
          isAdded: !canonicalDefault,
        });
      }
    }
    return [...map.values()].sort((a, b) =>
      a.name.localeCompare(b.name, undefined, { sensitivity: "base" }),
    );
  }, [defaultByLower, overrides]);

  const effectiveNames = useMemo(
    () => effectiveCompanies.map((c) => c.name),
    [effectiveCompanies],
  );

  async function handleToggleTier(tier: CompanyTier, turnOn: boolean) {
    setCompaniesBusy(true);
    setCompaniesState("saving");
    const supabase = createClient();
    const effectiveLower = new Set(effectiveNames.map((n) => n.toLowerCase()));

    try {
      const toUpsert: Array<{ user_id: string; company: string; action: "add" | "remove" }> = [];
      const toDeleteExact: string[] = [];

      if (turnOn) {
        const seenMissing = new Set<string>();
        for (const company of tier.companies) {
          const lower = company.toLowerCase();
          if (effectiveLower.has(lower) || seenMissing.has(lower)) continue;
          seenMissing.add(lower);
          const canonical = defaultByLower.get(lower) ?? company;
          toUpsert.push({ user_id: userId, company: canonical, action: "add" });
          for (const existing of overrides) {
            if (existing.company.toLowerCase() === lower && existing.company !== canonical) {
              toDeleteExact.push(existing.company);
            }
          }
        }
      } else {
        const otherOnTiers = COMPANY_TIERS.filter(
          (t) =>
            t.slug !== tier.slug &&
            t.companies.every((c) => effectiveLower.has(c.toLowerCase())),
        );
        const protectedLower = new Set(
          otherOnTiers.flatMap((t) => t.companies.map((c) => c.toLowerCase())),
        );
        const seenOff = new Set<string>();
        for (const company of tier.companies) {
          const lower = company.toLowerCase();
          if (protectedLower.has(lower) || seenOff.has(lower)) continue;
          seenOff.add(lower);
          const spellings = defaultSpellings.get(lower);
          if (spellings) {
            for (const name of spellings) toUpsert.push({ user_id: userId, company: name, action: "remove" });
            for (const existing of overrides) {
              if (existing.company.toLowerCase() === lower && !spellings.includes(existing.company)) {
                toDeleteExact.push(existing.company);
              }
            }
          } else {
            for (const existing of overrides) {
              if (existing.company.toLowerCase() === lower && existing.action === "add") {
                toDeleteExact.push(existing.company);
              }
            }
          }
        }
      }

      if (toDeleteExact.length > 0) {
        const { error: delError } = await supabase
          .from("user_top_company_overrides")
          .delete()
          .eq("user_id", userId)
          .in("company", toDeleteExact);
        if (delError) throw delError;
      }

      if (toUpsert.length > 0) {
        const { error: upsertError } = await supabase
          .from("user_top_company_overrides")
          .upsert(toUpsert, { onConflict: "user_id,company" })
          .select("company");
        if (upsertError) throw upsertError;
      }

      const deletedSet = new Set(toDeleteExact);
      const upsertedMap = new Map(toUpsert.map((row) => [row.company, row.action]));
      setOverrides((current) => {
        const remaining = current.filter(
          (o) => !deletedSet.has(o.company) && !upsertedMap.has(o.company),
        );
        const added: Override[] = toUpsert.map((r) => ({ company: r.company, action: r.action }));
        return [...remaining, ...added];
      });
      setCompaniesState("saved");
    } catch (err) {
      console.error("Failed to toggle company preset", err);
      setCompaniesState("error");
    } finally {
      setCompaniesBusy(false);
    }
  }

  async function handleRemoveCompany(item: EffectiveCompany) {
    setCompaniesBusy(true);
    setCompaniesState("saving");
    const supabase = createClient();
    const lower = item.name.toLowerCase();

    try {
      if (item.isDefault) {
        const spellings = defaultSpellings.get(lower) ?? [item.name];
        const staleNames = overrides
          .filter((o) => o.company.toLowerCase() === lower && !spellings.includes(o.company))
          .map((o) => o.company);
        if (staleNames.length > 0) {
          const { error: delError } = await supabase
            .from("user_top_company_overrides")
            .delete()
            .eq("user_id", userId)
            .in("company", staleNames);
          if (delError) throw delError;
        }
        const { error } = await supabase
          .from("user_top_company_overrides")
          .upsert(
            spellings.map((name) => ({ user_id: userId, company: name, action: "remove" as const })),
            { onConflict: "user_id,company" },
          )
          .select("company");
        if (error) throw error;

        setOverrides((current) => [
          ...current.filter((o) => o.company.toLowerCase() !== lower),
          ...spellings.map((name) => ({ company: name, action: "remove" as const })),
        ]);
      } else {
        const exactMatches = overrides
          .filter((o) => o.company.toLowerCase() === lower)
          .map((o) => o.company);
        if (exactMatches.length > 0) {
          const { error } = await supabase
            .from("user_top_company_overrides")
            .delete()
            .eq("user_id", userId)
            .in("company", exactMatches);
          if (error) throw error;
        }
        setOverrides((current) => current.filter((o) => o.company.toLowerCase() !== lower));
      }
      setCompaniesState("saved");
    } catch (err) {
      console.error("Failed to remove company", err);
      setCompaniesState("error");
    } finally {
      setCompaniesBusy(false);
    }
  }

  async function handleAddCompany(rawName: string): Promise<boolean> {
    const trimmed = rawName.trim();
    const lower = trimmed.toLowerCase();
    if (effectiveNames.some((n) => n.toLowerCase() === lower)) {
      return true;
    }

    setCompaniesBusy(true);
    setCompaniesState("saving");
    const supabase = createClient();

    try {
      const canonicalDefault = defaultByLower.get(lower);
      if (canonicalDefault) {
        const matchingRemoves = overrides
          .filter((o) => o.company.toLowerCase() === lower && o.action === "remove")
          .map((o) => o.company);
        if (matchingRemoves.length > 0) {
          const { error } = await supabase
            .from("user_top_company_overrides")
            .delete()
            .eq("user_id", userId)
            .in("company", matchingRemoves);
          if (error) throw error;
        }
        setOverrides((current) =>
          current.filter((o) => !(o.company.toLowerCase() === lower && o.action === "remove")),
        );
      } else {
        const { error } = await supabase
          .from("user_top_company_overrides")
          .upsert(
            { user_id: userId, company: trimmed, action: "add" },
            { onConflict: "user_id,company" },
          )
          .select("company");
        if (error) throw error;
        setOverrides((current) => [
          ...current.filter((o) => o.company.toLowerCase() !== lower),
          { company: trimmed, action: "add" },
        ]);
      }
      setCompaniesState("saved");
      return true;
    } catch (err) {
      console.error("Failed to add company", err);
      setCompaniesState("error");
      return false;
    } finally {
      setCompaniesBusy(false);
    }
  }

  async function handleResetCompanies() {
    setCompaniesBusy(true);
    setCompaniesState("saving");
    try {
      const { error } = await createClient()
        .from("user_top_company_overrides")
        .delete()
        .eq("user_id", userId)
        .select("company");
      if (error) throw error;
      setOverrides([]);
      setCompaniesState("saved");
    } catch (err) {
      console.error("Failed to reset companies", err);
      setCompaniesState("error");
    } finally {
      setCompaniesBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="container page st-page">
        <div className="st-header">
          <h1>Settings</h1>
        </div>
        <div className="panel st-skeleton" role="status" aria-label="Loading settings">
          <div className="sk st-sk-line" style={{ width: "36%" }} />
          <div className="sk st-sk-line" style={{ width: "80%" }} />
          <div className="sk st-sk-line" style={{ width: "62%" }} />
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="container page st-page">
        <div className="st-header">
          <h1>Settings</h1>
        </div>
        <div className="panel st-section">
          <p className="notice error" role="alert" style={{ margin: 0 }}>
            {loadError}
          </p>
          <div>
            <button type="button" className="btn" onClick={() => window.location.reload()}>
              Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="container page st-page">
      <div className="st-header">
        <h1>Settings</h1>
      </div>

      <div className="st-stack">
        {/* 1. Profile and alerts */}
        <section className="panel st-section" aria-labelledby="st-profile-heading">
          <div className="st-section-head">
            <h2 id="st-profile-heading" className="st-section-title">
              Profile and alerts
            </h2>
            <StatusText state={profileState} />
          </div>

          <div className="st-field">
            <label className="st-label" htmlFor="st-display-name">
              Display name
            </label>
            <input
              id="st-display-name"
              type="text"
              className="input"
              value={profile.display_name ?? ""}
              onChange={(e) => updateProfile({ display_name: e.target.value })}
              placeholder="Your name"
            />
          </div>

          <div className="st-field">
            <span className="st-label">Discord</span>
            <div className="st-discord-row">
              {discordStatus.connected ? (
                <div className="st-discord-info">
                  <span className="st-dot-ok" aria-hidden="true" />
                  <span>{discordStatus.label}</span>
                </div>
              ) : (
                <>
                  <span className="muted" style={{ fontSize: 13 }}>
                    Not connected
                  </span>
                  <button type="button" className="btn" onClick={() => void connectDiscord()}>
                    Connect Discord
                  </button>
                </>
              )}
            </div>
          </div>

          <div className="st-switch-list">
            <div className="st-switch-row">
              <div className="st-switch-meta">
                <label className="st-switch-label" htmlFor="st-notify-dm">
                  Discord DMs for new roles at your companies
                </label>
              </div>
              <button
                id="st-notify-dm"
                type="button"
                role="switch"
                aria-checked={profile.notify_dm}
                className="st-switch"
                onClick={() => updateProfile({ notify_dm: !profile.notify_dm })}
              >
                <span className="st-switch-thumb" aria-hidden="true" />
              </button>
            </div>

            <div className="st-switch-row" data-disabled="true">
              <div className="st-switch-meta">
                <label className="st-switch-label" htmlFor="st-notify-browser">
                  Browser notifications
                </label>
                <span className="st-switch-hint">Coming soon</span>
              </div>
              <button
                id="st-notify-browser"
                type="button"
                role="switch"
                aria-checked={false}
                disabled
                className="st-switch"
              >
                <span className="st-switch-thumb" aria-hidden="true" />
              </button>
            </div>
          </div>

          {accountError && (
            <p className="error-text" role="alert" style={{ margin: 0 }}>
              {accountError}
            </p>
          )}

          <div className="st-account-row">
            <span className="st-account-email">{email}</span>
            <button type="button" className="btn" onClick={() => void signOut()}>
              Sign out
            </button>
          </div>
        </section>

        {/* 2. What you're looking for */}
        <section className="panel st-section" aria-labelledby="st-prefs-heading">
          <div className="st-section-head">
            <h2 id="st-prefs-heading" className="st-section-title">
              What you&apos;re looking for
            </h2>
            <StatusText state={prefsState} />
          </div>

          <ChipInput
            id="st-roles"
            label="Roles"
            values={prefs.roles}
            onChange={(roles) => updatePrefs({ roles })}
            placeholder="Software Engineer, Backend…"
          />

          <ChipInput
            id="st-locations"
            label="Locations"
            values={prefs.locations}
            onChange={(locations) => updatePrefs({ locations })}
            placeholder="Remote, Austin, New York…"
          />

          <ChipInput
            id="st-terms"
            label="Terms"
            values={prefs.terms}
            onChange={(terms) => updatePrefs({ terms })}
            placeholder="Summer 2027, Fall 2027…"
            suggestions={TERM_SUGGESTIONS}
          />

          <ChipInput
            id="st-exclude-roles"
            label="Exclude roles"
            values={prefs.exclude_roles}
            onChange={(exclude_roles) => updatePrefs({ exclude_roles })}
            placeholder="Senior, PhD required…"
          />

          <div className="st-field">
            <span className="st-label">Categories</span>
            <div className="st-cat-grid" role="group" aria-label="Categories">
              {CATEGORIES.map((category) => {
                const pressed = prefs.categories.includes(category);
                return (
                  <button
                    key={category}
                    type="button"
                    className="chip st-cat-chip"
                    aria-pressed={pressed}
                    onClick={() => toggleCategory(category)}
                  >
                    {category}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="st-switch-list">
            <div className="st-switch-row">
              <div className="st-switch-meta">
                <label className="st-switch-label" htmlFor="st-keep-unknown-terms">
                  Include roles with no listed term
                </label>
              </div>
              <button
                id="st-keep-unknown-terms"
                type="button"
                role="switch"
                aria-checked={prefs.keep_unknown_terms}
                className="st-switch"
                onClick={() => updatePrefs({ keep_unknown_terms: !prefs.keep_unknown_terms })}
              >
                <span className="st-switch-thumb" aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="st-inline-field">
            <label className="st-label" htmlFor="st-follow-up-days">
              Follow up after N days
            </label>
            <input
              id="st-follow-up-days"
              type="number"
              min={0}
              max={365}
              className="input st-number-input"
              value={followUpText}
              onChange={(e) => {
                const raw = e.target.value;
                setFollowUpText(raw);
                const parsed = Number(raw);
                if (raw.trim() !== "" && Number.isFinite(parsed)) {
                  updatePrefs({ follow_up_days: clampFollowUpDays(parsed) });
                }
              }}
              onBlur={() => {
                const clamped = clampFollowUpDays(Number(followUpText));
                setFollowUpText(String(clamped));
                if (clamped !== prefs.follow_up_days) {
                  updatePrefs({ follow_up_days: clamped });
                }
              }}
            />
          </div>
        </section>

        {/* 3. Your companies */}
        <section id="companies" className="panel st-section" aria-labelledby="st-companies-heading">
          <div className="st-section-head">
            <div>
              <h2 id="st-companies-heading" className="st-section-title">
                Your companies
              </h2>
              <p className="st-section-sub">These get the pings.</p>
            </div>
            <StatusText state={companiesState} />
          </div>

          <CompanyPresets
            effectiveCompanies={effectiveNames}
            busy={companiesBusy}
            onToggleTier={(tier, turnOn) => void handleToggleTier(tier, turnOn)}
          />

          <CompanyList
            companies={effectiveCompanies}
            busy={companiesBusy}
            hasOverrides={overrides.length > 0}
            onRemove={handleRemoveCompany}
            onAdd={handleAddCompany}
            onReset={handleResetCompanies}
          />
        </section>
      </div>
    </div>
  );
}
