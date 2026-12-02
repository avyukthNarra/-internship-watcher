"use client";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  console.error(error);
  return <div className="container page">
    <section className="panel feed-empty" role="alert">
      <h2>Something went wrong</h2>
      <p>We couldn’t load this page. Try again in a moment.</p>
      <button type="button" className="btn btn-primary" onClick={reset}>Try again</button>
    </section>
  </div>;
}
