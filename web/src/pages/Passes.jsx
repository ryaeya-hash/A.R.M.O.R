import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Button, Card, Select } from "../components/ui.jsx";
import { localISO } from "../utils.js";

export default function Passes() {
  const { token } = useAuth();
  const [lines, setLines] = useState({});
  const [passes, setPasses] = useState(null);
  const [line, setLine] = useState("");
  const [source, setSource] = useState("");
  const [destination, setDestination] = useState("");
  const [travelClass, setTravelClass] = useState("second");
  const [duration, setDuration] = useState("monthly");
  const [startDate, setStartDate] = useState(localISO());
  const [concession, setConcession] = useState(false);
  const [slip, setSlip] = useState(null);
  const [identity, setIdentity] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function reload() {
    const [l, p] = await Promise.all([request("/local/lines"), request("/passes/me", { token })]);
    setLines(l); setPasses(p);
    if (!line && Object.keys(l).length) setLine(Object.keys(l)[0]);
  }
  useEffect(() => { reload().catch((e) => setError(e.message)); }, [token]);
  const stations = lines[line] || [];
  useEffect(() => {
    if (!stations.includes(source)) setSource(stations[0] || "");
    const fromIndex = stations.indexOf(source);
    if (!stations.includes(destination) || stations.indexOf(destination) <= fromIndex)
      setDestination(stations[fromIndex + 1] || stations.find((s) => s !== source) || "");
  }, [line, lines, source, destination]);

  async function submit(e) {
    e.preventDefault(); setError(""); setMessage("");
    if (concession && (!slip || !identity)) return setError("Upload both the college concession slip and identity proof.");
    const form = new FormData();
    Object.entries({ source, destination, line, travel_class: travelClass, duration, start_date: startDate,
      concession: concession ? "true" : "false" }).forEach(([k, v]) => form.append(k, v));
    if (concession) { form.append("concession_slip", slip); form.append("identity_proof", identity); }
    setBusy(true);
    try {
      const p = await request("/passes", { method: "POST", token, form });
      setMessage(p.status === "pending_review" ? "Pass request sent. Staff will review both documents before activating the pass." : "Pass created and active.");
      setSlip(null); setIdentity(null); setConcession(false);
      e.target.reset();
      await reload();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <div className="max-w-4xl mx-auto mt-8 px-4 pb-10">
    <h1 className="text-2xl font-bold text-navy mb-1">Rail passes</h1>
    <p className="text-sm text-slate-500 mb-5">Sample fares only. A pass covers the chosen route without GPS tracking or a separate journey ticket.</p>
    {error && <Alert>{error}</Alert>}{message && <Alert type="success">{message}</Alert>}
    <Card className="mb-6">
      <h2 className="text-lg font-bold text-navy mb-4">Apply for a pass</h2>
      <form onSubmit={submit}>
        <Select label="Line" value={line} onChange={(e) => setLine(e.target.value)}>
          {Object.keys(lines).map((n) => <option key={n}>{n}</option>)}
        </Select>
        <div className="grid sm:grid-cols-2 gap-3">
          <Select label="From" value={source} onChange={(e) => setSource(e.target.value)}>{stations.slice(0, -1).map((s) => <option key={s}>{s}</option>)}</Select>
          <Select label="To" value={destination} onChange={(e) => setDestination(e.target.value)}>{stations.slice(stations.indexOf(source) + 1).map((s) => <option key={s}>{s}</option>)}</Select>
        </div>
        <div className="grid sm:grid-cols-3 gap-3">
          <Select label="Class" value={travelClass} onChange={(e) => setTravelClass(e.target.value)}><option value="second">Second class</option><option value="first">First class</option></Select>
          <Select label="Duration" value={duration} onChange={(e) => setDuration(e.target.value)}><option value="monthly">Monthly · 30 days</option><option value="quarterly">Quarterly · 90 days</option><option value="half-yearly">Half-yearly · 180 days</option></Select>
          <label className="block mb-4"><span className="block text-sm font-medium text-slate-700 mb-1">Start date</span><input type="date" min={localISO()} value={startDate} onChange={(e) => setStartDate(e.target.value)} className="w-full rounded-md border border-slate-300 px-3 py-2" /></label>
        </div>
        <label className="flex gap-2 items-start text-sm text-slate-700 mb-4 p-3 rounded-md bg-amber/10 border border-amber/40">
          <input type="checkbox" checked={concession} onChange={(e) => setConcession(e.target.checked)} className="mt-1" />
          <span>Request a college concession. Both documents are required and the pass stays inactive until staff verify them. This prototype applies a 50% concession after approval.</span>
        </label>
        {concession && <div className="grid sm:grid-cols-2 gap-3 mb-4">
          <label className="text-sm">College concession slip<input required type="file" accept=".pdf,image/jpeg,image/png" onChange={(e) => setSlip(e.target.files?.[0] || null)} className="block w-full mt-1 text-xs" /></label>
          <label className="text-sm">Identity proof<input required type="file" accept=".pdf,image/jpeg,image/png" onChange={(e) => setIdentity(e.target.files?.[0] || null)} className="block w-full mt-1 text-xs" /></label>
        </div>}
        <Button disabled={busy}>{busy ? "Submitting…" : concession ? "Submit documents for review" : "Create and activate pass"}</Button>
      </form>
    </Card>
    <h2 className="text-lg font-bold text-navy mb-3">My passes</h2>
    {passes === null ? <p className="text-slate-500">Loading…</p> : passes.length === 0 ? <Card>No passes yet.</Card> :
      <div className="grid sm:grid-cols-2 gap-3">{passes.map((p) => <Card key={p.id} className="flex gap-4 items-center">
        {p.pass_code && <QRCodeSVG value={p.pass_code} size={76} />}
        <div>
        <div className="font-bold text-navy">{p.pass_code}</div><div>{p.source} to {p.destination} · {p.line}</div>
        <div className="text-sm text-slate-600">{p.duration} · {p.travel_class} · {p.start_date} to {p.end_date}</div>
        <div className="mt-1">Rs. {p.fare.toFixed(2)} · <b>{p.status.replaceAll("_", " ")}</b></div>
        {p.concession_requested && <div className="text-xs text-slate-500 mt-1">Concession {p.concession_verified ? "verified" : "under review"}{p.review_note ? ` · ${p.review_note}` : ""}</div>}
        </div>
      </Card>)}</div>}
  </div>;
}
