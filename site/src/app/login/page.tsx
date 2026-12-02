import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { OAuthButtons } from "@/components/oauth-buttons";
import { BRAND } from "@/lib/brand";
import { safeNextPath } from "@/lib/utils";
import "@/styles/settings.css";

export default async function Login({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; error?: string }>;
}) {
  const params = await searchParams;
  const next = safeNextPath(params.next, "http://localhost") ?? "/";
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (user) redirect(next);

  return (
    <div className="container page">
      <div className="st-login-wrap">
        <section className="panel st-login-card" aria-labelledby="st-login-heading">
          <div className="st-login-brand">
            <svg viewBox="0 0 40 40" fill="none" aria-hidden="true">
              <path
                d="M3 30h8l5-10 5 6 6-14 5 8h5"
                stroke="var(--accent)"
                strokeWidth="3.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <path d="M27 12l-3-3h6z" fill="var(--accent)" />
            </svg>
            <span className="st-login-wordmark">
              {BRAND}
              <span style={{ color: "var(--accent)" }}> ▲</span>
            </span>
          </div>

          <div>
            <h1 id="st-login-heading" className="st-login-title">
              Sign in to save and track roles
            </h1>
            <p className="st-login-sub" style={{ marginTop: 6 }}>
              Free. We only use your account to save roles and send the alerts you choose.
            </p>
          </div>

          {params.error && (
            <p className="notice error" role="alert" style={{ margin: 0 }}>
              Sign-in could not be completed. Please try again.
            </p>
          )}

          <OAuthButtons next={next} />
        </section>
      </div>
    </div>
  );
}
