import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import AuthImage from "../components/AuthImage.jsx";
import { Card, Alert } from "../components/ui.jsx";

export default function StaffDashboard() {
  const { token, user } = useAuth();
  const [summary, setSummary] = useState(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    request("/staff/summary", { token }).then(setSummary).catch(() => {});
  }, [token]);

  async function onSearch(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      setResults(await request("/staff/passengers?q=" + encodeURIComponent(q.trim()), { token }));
    } catch (err) {
      setError(err.message);
      setResults(null);
    } finally {
      setLoading(false);
    }
  }

  const stat = (label, value) => (
    <Card className="text-center py-4">
      <div className="text-2xl font-bold text-navy">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </Card>
  );

  return (
    <div className="max-w-3xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy">Welcome, {user.name}</h1>
      <p className="text-sm text-slate-500 mb-5">Find a registered passenger to book a ticket, or register a new one.</p>

      <div className="grid grid-cols-3 gap-3 mb-6">
        {stat("Tickets today", summary ? summary.tickets_today : "-")}
        {stat("Cash today", summary ? `Rs. ${summary.cash_today}` : "-")}
        {stat("Printed today", summary ? summary.printed_today : "-")}
      </div>

      <Card className="mb-6">
        <form onSubmit={onSearch} className="flex gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Passenger ID (SR-P-10001), phone, name or email"
            className="flex-1 rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber" />
          <button type="submit" disabled={loading} className="rounded-md bg-navy text-white font-semibold px-5 hover:bg-navy-light disabled:opacity-50">
            {loading ? "..." : "Search"}
          </button>
        </form>
        {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      </Card>

      {results && results.length === 0 && (
        <Card>
          <p className="text-slate-700 mb-3">No registered passenger found. A passenger must be registered before a ticket can be issued.</p>
          <Link to="/staff/register" className="inline-block rounded-md bg-amber text-navy font-semibold px-4 py-2 hover:bg-amber-dark">Register new passenger</Link>
        </Card>
      )}

      <div className="space-y-3">
        {results?.map((p) => (
          <Card key={p.id} className="flex items-center gap-4 py-4">
            <AuthImage path={`/staff/passengers/${p.id}/photo`} className="w-16 h-16 rounded-full object-cover border-2 border-slate-200" alt={p.name} />
            <div className="flex-1 text-sm">
              <div className="font-bold text-navy text-base">{p.name}</div>
              <div className="text-slate-600">{p.passenger_code} · {p.phone}</div>
              <div className="text-xs text-slate-500">{p.email || "No email (registered at a counter)"}</div>
            </div>
            <Link to={`/staff/book/${p.id}`} className="rounded-md bg-navy text-white font-semibold px-4 py-2 hover:bg-navy-light">Book ticket</Link>
          </Card>
        ))}
      </div>

      {!results && (
        <p className="text-sm text-slate-500 text-center">
          New passenger? <Link to="/staff/register" className="text-navy font-semibold underline">Register them here</Link>.
        </p>
      )}
    </div>
  );
}
