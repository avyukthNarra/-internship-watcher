"use client";

import { useState } from "react";
import { createClient } from "@/lib/supabase/client";

export function OAuthButtons({ next = "/" }: { next?: string }) {
  const [pending, setPending] = useState<"discord" | "google" | null>(null);
  const [error, setError] = useState("");

  async function signIn(provider: "discord" | "google") {
    setError("");
    setPending(provider);
    const supabase = createClient();
    const { error: authError } = await supabase.auth.signInWithOAuth({
      provider,
      options: {
        redirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`,
      },
    });
    if (authError) {
      console.error("OAuth sign-in failed", authError);
      setError("Couldn’t start sign-in. Check your connection and try again.");
      setPending(null);
    }
  }

  return (
    <div className="st-oauth-stack">
      {error && (
        <p className="notice error" role="alert" style={{ margin: 0 }}>
          {error}
        </p>
      )}
      <button
        type="button"
        className="btn btn-primary btn-lg st-oauth-btn"
        disabled={pending !== null}
        onClick={() => void signIn("discord")}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M19.5 6.5A16 16 0 0 0 15.5 5l-.5 1a14 14 0 0 0-6 0L8.5 5a16 16 0 0 0-4 1.5C2 10.2 1.3 13.8 1.6 17.3A16 16 0 0 0 6.5 19.5l1-1.6a10 10 0 0 1-1.6-.8l.4-.3a11 11 0 0 0 11.4 0l.4.3a10 10 0 0 1-1.6.8l1 1.6a16 16 0 0 0 4.9-2.2c.4-4-.6-7.6-2.9-10.8ZM9 14.5c-.9 0-1.6-.8-1.6-1.8S8.1 11 9 11s1.6.8 1.6 1.7-.7 1.8-1.6 1.8Zm6 0c-.9 0-1.6-.8-1.6-1.8S14.1 11 15 11s1.6.8 1.6 1.7-.7 1.8-1.6 1.8Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
        </svg>
        {pending === "discord" ? "Connecting…" : "Continue with Discord"}
      </button>
      <button
        type="button"
        className="btn btn-lg st-oauth-btn"
        disabled={pending !== null}
        onClick={() => void signIn("google")}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M21 12.2c0-.7-.1-1.3-.2-1.9H12v3.7h5a4.3 4.3 0 0 1-1.9 2.8v2.3h3.1c1.8-1.7 2.8-4.1 2.8-6.9Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
          <path
            d="M12 21c2.5 0 4.6-.8 6.2-2.2l-3.1-2.3c-.8.6-1.9.9-3.1.9-2.4 0-4.4-1.6-5.1-3.8H3.7v2.4A9 9 0 0 0 12 21Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
          <path
            d="M6.9 13.6a5.4 5.4 0 0 1 0-3.2V8H3.7a9 9 0 0 0 0 8l3.2-2.4Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
          <path
            d="M12 6.6c1.4 0 2.6.5 3.6 1.4l2.7-2.7A9 9 0 0 0 3.7 8l3.2 2.4c.7-2.2 2.7-3.8 5.1-3.8Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
        </svg>
        {pending === "google" ? "Connecting…" : "Continue with Google"}
      </button>
    </div>
  );
}
