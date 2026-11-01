import { useEffect, useState } from "react";
import { fetchBlob, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Button, Card, Select } from "../components/ui.jsx";
import { localISO } from "../utils.js";

export default function StaffPasses() {
  const { token } = useAuth();
  const [pending, setPending] = useState([]);
  const [lines, setLines] = useState({});
  const [line, setLine] = useState("");
  const [source, setSource] = useState("");
  const [destination, setDestination] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function reload() {
    const [p, l] = await Promise.all([request("/staff/passes/pending", { token }), request("/local/lines")]);
    setPending(p); setLines(l);
    if (!line && Object.keys(l).length) setLine(Object.keys(l)[0]);
  }
  useEffect(() => { reload().catch((e) => setError(e.message)); }, [token]);
  const stations = lines[line] || [];
  useEffect(() => {
    if (!stations.includes(source)) setSource(stations[0] || "");
    if (!stations.includes(destination) || destination === source) setDestination(stations[1] || "");
  }, [line, lines]);

  async function openDoc(id, kind) {
    try {
      const blob = await fetchBlob(`/staff/passes/${id}/documents/${kind}`, token);
      const url = URL.createObjectURL(blob); window.open(url, "_blank", "noopener");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { setError(e.message); }
  }
  async function review(id, decision) {
    setError("");
    const note = decision === "reject" ? (window.prompt("Reason for rejection (shown to passenger):", "") || "Documents could not be verified.") : "";
    try { await request(`/staff/passes/${id}/review`, { method: "POST", token, body: { decision, note } }); setMessage(`Pass request ${decision}d.`); await reload(); }
    catch (e) { setError(e.message); }
  }
  async function issueAtCounter(e) {
    e.preventDefault(); setError(""); setMessage("");
    const fd = new FormData(e.currentTarget);
    if (fd.get("concession") === "on" && (!fd.get("concession_slip")?.size || !fd.get("identity_proof")?.size)) return setError("Both documents are required for a concession request.");
    fd.set("source", source); fd.set("destination", destination); fd.set("line", line); fd.set("concession", fd.get("concession") === "on" ? "true" : "false");
    setBusy(true);
    try { const p = await request("/staff/passes", { method: "POST", token, form: fd }); setMessage(`Pass ${p.pass_code} created (${p.status.replaceAll("_", " ")}).`); e.currentTarget.reset(); await reload(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <div className="max-w-4xl mx-auto mt-8 px-4 pb-10">
    <h1 className="text-2xl font-bold text-navy mb-4">Pass desk</h1>
    {error && <Alert>{error}</Alert>}{message && <Alert type="success">{message}</Alert>}
    <Card className="mb-6">
      <h2 className="text-lg font-bold text-navy mb-3">Issue a counter pass</h2>
      <form onSubmit={issueAtCounter}>
        <label className="block mb-4"><span className="block text-sm font-medium text-slate-700 mb-1">Passenger ID</span><input required name="passenger_id" type="number" min="1" className="w-full rounded-md border border-slate-300 px-3 py-2" /></label>
        <Select label="Line" value={line} onChange={(e) => setLine(e.target.value)}>{Object.keys(lines).map((n) => <option key={n}>{n}</option>)}</Select>
          <div className="grid sm:grid-cols-2 gap-3"><Select label="From" value={source} onChange={(e) => setSource(e.target.value)}>{stations.slice(0, -1).map((s) => <option key={s}>{s}</option>)}</Select><Select label="To" value={destination} onChange={(e) => setDestination(e.target.value)}>{stations.slice(stations.indexOf(source) + 1).map((s) => <option key={s}>{s}</option>)}</Select></div>
        <div className="grid sm:grid-cols-3 gap-3">
          <Select label="Class" name="travel_class"><option value="second">Second class</option><option value="first">First class</option></Select>
          <Select label="Duration" name="duration"><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="half-yearly">Half-yearly</option></Select>
          <label className="block mb-4"><span className="block text-sm font-medium text-slate-700 mb-1">Start date</span><input required name="start_date" type="date" min={localISO()} defaultValue={localISO()} className="w-full rounded-md border border-slate-300 px-3 py-2" /></label>
        </div>
        <label className="flex gap-2 items-center text-sm mb-3"><input name="concession" type="checkbox" />Concession requested (attach both documents)</label>
        <div className="grid sm:grid-cols-2 gap-3 mb-4"><label className="text-sm">College slip<input name="concession_slip" type="file" accept=".pdf,image/jpeg,image/png" className="block mt-1 text-xs" /></label><label className="text-sm">Identity proof<input name="identity_proof" type="file" accept=".pdf,image/jpeg,image/png" className="block mt-1 text-xs" /></label></div>
        <Button disabled={busy}>{busy ? "Issuing…" : "Issue pass"}</Button>
      </form>
    </Card>
    <h2 className="text-lg font-bold text-navy mb-3">Concession requests to verify</h2>
    {pending.length === 0 ? <Card>No pending concession documents.</Card> : <div className="space-y-3">{pending.map((p) => <Card key={p.id}>
      <div className="flex flex-wrap justify-between gap-2"><div><div className="font-bold text-navy">{p.pass_code} · {p.passenger_name}</div><div className="text-sm">{p.source} to {p.destination} · {p.line} · {p.duration}</div><div className="text-xs text-slate-500">{p.travel_class} · {p.start_date} to {p.end_date}</div></div><div className="font-semibold">Rs. {p.fare.toFixed(2)} before concession</div></div>
      <div className="flex gap-2 mt-4"><button onClick={() => openDoc(p.id, "slip")} className="text-sm text-navy underline">View college slip</button><button onClick={() => openDoc(p.id, "identity")} className="text-sm text-navy underline">View identity proof</button></div>
      <div className="flex gap-2 mt-4"><button onClick={() => review(p.id, "approve")} className="rounded-md bg-green-700 text-white px-4 py-2 text-sm font-semibold">Verify and activate (50% off)</button><button onClick={() => review(p.id, "reject")} className="rounded-md border border-red-300 text-red-700 px-4 py-2 text-sm font-semibold">Reject</button></div>
    </Card>)}</div>}
  </div>;
}
