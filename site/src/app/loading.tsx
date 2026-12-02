export default function Loading() {
  return <div className="container page" role="status" aria-label="Loading roles">
    <div className="sk" style={{ height: 28, width: 320, marginBottom: 20 }} />
    <div className="sk" style={{ height: 38, marginBottom: 24 }} />
    <div className="row-list">
      {Array.from({ length: 8 }, (_, index) => <div className="skeleton-row" key={index}>
        <div className="sk" style={{ width: 36, height: 36, borderRadius: 8 }} />
        <div style={{ display: "grid", gap: 8 }}><div className="sk" style={{ height: 16, width: "62%" }} /><div className="sk" style={{ height: 12, width: "44%" }} /></div>
        <div className="sk" style={{ height: 30 }} />
      </div>)}
    </div>
    <span className="sr-only">Loading roles…</span>
  </div>;
}
