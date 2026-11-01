import { useEffect, useState } from "react";
import { request, fetchBlob } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Card } from "../components/ui.jsx";

function EvidenceClip({ id, token }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let objectUrl = "";
    fetchBlob(`/review/cctv-alerts/${id}/clip`, token)
      .then((blob) => { objectUrl = URL.createObjectURL(blob); if (active) setUrl(objectUrl); })
      .catch((e) => setError(e.message));
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [id, token]);
  if (error) return <p className="text-xs text-slate-500">Evidence clip unavailable.</p>;
  return url ? <video className="mt-3 w-full max-h-80 rounded bg-black" controls src={url} />
    : <p className="text-xs text-slate-500 mt-3">Loading private evidence clip…</p>;
}

const label = (type) => ({ first: "First-class", second: "Second-class", divyangjan: "Divyangjan", unknown: "Coach type not set" }[type] || type);

export default function CctvAlerts() {
  const { token } = useAuth();
  const [alerts, setAlerts] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(0);
  const [message, setMessage] = useState("");

  async function refresh() {
    setError("");
    try { setAlerts(await request("/review/cctv-alerts", { token })); }
    catch (e) { setError(e.message); setAlerts([]); }
  }
  useEffect(() => { refresh(); }, [token]);

  async function decide(item, decision, divyangjan_status) {
    setBusy(item.id); setError(""); setMessage("");
    try {
      const result = await request(`/review/cctv-alerts/${item.id}/decision`, {
        method: "POST", token, body: { decision, divyangjan_status,
          note: decision === "confirm" ? "TC verified CCTV case and ticket/eligibility details." : "TC reviewed and dismissed CCTV case." },
      });
      setMessage(result.challan_code ? `Reviewed. Challan ${result.challan_code} issued.` : "Reviewed and dismissed.");
      await refresh();
    } catch (e) { setError(e.message); }
    finally { setBusy(0); }
  }

  return <main className="max-w-5xl mx-auto mt-8 px-4 pb-10">
    <h1 className="text-2xl font-bold text-navy mb-2">Internal CCTV review</h1>
    <p className="text-sm text-slate-600 mb-4">Only staff can view these clips. Every possible case needs a TC/Admin decision before a challan is issued.</p>
    {error && <Alert>{error}</Alert>}{message && <Alert>{message}</Alert>}
    {alerts === null && <p className="text-slate-500">Loading review queue…</p>}
    {alerts?.length === 0 && <Card><p className="text-slate-600">No CCTV cases are waiting for review.</p></Card>}
    <div className="space-y-4">{alerts?.map((item) => {
      const divyang = item.coach_type === "divyangjan";
      return <Card key={item.id}>
        <div className="flex flex-wrap justify-between gap-2">
          <div><h2 className="font-bold text-navy">{item.violation_type === "wrong_coach" ? "Possible coach access violation" : "Identity needs review"}</h2>
            <p className="text-sm text-slate-600">{item.line || "Railway"} · Train {item.train_number} · Coach {item.coach} ({label(item.coach_type)}) · Camera {item.camera || "—"} · {item.station || ""}</p></div>
          <span className="text-xs text-slate-500">{item.occurred_at ? new Date(item.occurred_at + (String(item.occurred_at).endsWith("Z") ? "" : "Z")).toLocaleString() : ""}</span>
        </div>
        <p className="text-sm mt-3">{item.description}</p>
        {item.passenger && <div className="text-sm mt-2 text-slate-700">Possible match: <b>{item.passenger.name}</b> ({item.passenger.passenger_code || "no passenger code"}) · Divyangjan status: <b>{item.passenger.divyangjan_status}</b></div>}
        {item.ticket && <p className="text-sm text-slate-700">Ticket {item.ticket.ticket_code} · {item.ticket.travel_class} class</p>}
        {item.has_clip && <EvidenceClip id={item.id} token={token} />}
        <div className="flex flex-wrap gap-2 mt-4">
          {divyang && item.passenger ? <>
            <button disabled={busy === item.id} onClick={() => decide(item, "dismiss", "eligible")} className="px-3 py-2 rounded bg-green-700 text-white text-sm disabled:opacity-50">Verify eligible · dismiss</button>
            <button disabled={busy === item.id} onClick={() => decide(item, "confirm", "ineligible")} className="px-3 py-2 rounded bg-red-700 text-white text-sm disabled:opacity-50">Verify ineligible · issue challan</button>
          </> : item.passenger ? <>
            <button disabled={busy === item.id} onClick={() => decide(item, "confirm")} className="px-3 py-2 rounded bg-red-700 text-white text-sm disabled:opacity-50">Confirm · issue challan</button>
            <button disabled={busy === item.id} onClick={() => decide(item, "dismiss")} className="px-3 py-2 rounded border text-sm disabled:opacity-50">Dismiss</button>
          </> : <button disabled={busy === item.id} onClick={() => decide(item, "dismiss")} className="px-3 py-2 rounded border text-sm disabled:opacity-50">Dismiss unidentified case</button>}
        </div>
        {divyang && <p className="text-xs text-slate-500 mt-2">Eligibility must be checked by staff using the passenger’s documents. CCTV appearance is not used to infer disability.</p>}
      </Card>;
    })}</div>
  </main>;
}
