import { useEffect, useState } from "react";
import { fetchBlob, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Card } from "../components/ui.jsx";

function FollowupClip({ item, token }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let objectUrl = "";
    fetchBlob(`/review/tc-cctv-followups/${item.id}/clip`, token)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        if (active) setUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch((e) => { if (active) setError(e.message); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [item.id, token]);

  if (error) return <p className="text-sm text-red-700 mt-3">Could not load this incident clip: {error}</p>;
  return url ? <video className="mt-3 w-full max-h-96 rounded bg-black" src={url} controls playsInline />
    : <p className="text-sm text-slate-500 mt-3">Loading incident clip…</p>;
}

export default function TcCctvFollowups() {
  const { token, user } = useAuth();
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(0);
  const [message, setMessage] = useState("");
  async function refresh() {
    try { setItems(await request("/review/tc-cctv-followups", { token })); }
    catch (e) { setError(e.message); }
  }
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 8000);
    return () => clearInterval(timer);
  }, [token]);

  async function claim(item) {
    setBusy(item.id); setError(""); setMessage("");
    try {
      await request(`/review/tc-cctv-followups/${item.id}/claim`, { method: "POST", token });
      setMessage(`You are responding to ${item.violation_code}. Other TCs can see that you are going.`);
      await refresh();
    } catch (e) { setError(e.message); await refresh(); }
    finally { setBusy(0); }
  }

  async function resolve(item, outcome) {
    setBusy(item.id); setError(""); setMessage("");
    try {
      const result = await request(`/review/tc-cctv-followups/${item.id}/resolve`, {
        method: "POST", token, body: { outcome },
      });
      setMessage(result.challan_code
        ? `Follow-up updated. Challan ${result.challan_code}${result.status === "challan_issued" ? " issued" : " closed"}.`
        : "The case was dismissed and closed.");
      await refresh();
    } catch (e) { setError(e.message); }
    finally { setBusy(0); }
  }

  return <main className="max-w-5xl mx-auto mt-8 px-4 pb-10">
    <h1 className="text-2xl font-bold text-navy mb-2">TC incident follow-ups</h1>
    <p className="text-sm text-slate-600 mb-4">Every TC can see who has taken a case. A challan is issued only after the assigned TC checks the passenger and confirms the offence. The camera wall and full CCTV archive remain admin-only.</p>
    {error && <Alert>{error}</Alert>}{message && <Alert>{message}</Alert>}
    {items === null && !error && <p className="text-slate-500">Loading follow-ups…</p>}
    {items?.length === 0 && <Card><p className="text-slate-600">No CCTV incidents need follow-up.</p></Card>}
    <div className="space-y-4">{items?.map((item) => <Card key={item.id}>
      <div className="flex flex-wrap justify-between gap-2">
        <div>
          <h2 className="font-bold text-navy">Possible {String(item.violation_type || "CCTV incident").replaceAll("_", " ")} · {item.violation_code}</h2>
          <p className="text-sm text-slate-600">{item.line || "Section unknown"} · Train {item.train_number || "unknown"}{item.route ? ` (${item.route})` : ""} · Coach {item.coach || "unknown"} · {item.station || "station unknown"}</p>
          <p className="text-xs text-slate-500">Camera: {item.camera}</p>
        </div>
        <span className="text-xs text-slate-500">Alert created {item.occurred_at ? new Date(item.occurred_at + (String(item.occurred_at).endsWith("Z") ? "" : "Z")).toLocaleString() : ""}</span>
      </div>
      {item.possible_passenger && <p className="text-sm mt-2">Possible profile match: <b>{item.possible_passenger.name}</b> ({item.possible_passenger.passenger_code || "no passenger code"}). Confirm identity in person.</p>}
      {item.ticket_code && <p className="text-sm mt-1">Linked ticket: <b>{item.ticket_code}</b></p>}
      {item.claimed_by_name
        ? <p className="text-sm mt-2 rounded bg-sky-50 p-2">TC going: <b>{item.claimed_by_name}</b>{item.claimed_by_id === user?.id ? " (you)" : ""}</p>
        : <p className="text-sm mt-2 text-slate-500">No TC has taken this case yet.</p>}
      {item.challan_code && <p className="text-sm mt-2">Challan: <b>{item.challan_code}</b> · status {item.challan_status}</p>}
      <p className="text-sm mt-3">{item.description}</p>
      <p className="text-xs text-amber-dark mt-2">Saved demo footage has no embedded recording time or live train GPS. The train, station, and coach details shown are configured demo details, not live train position data.</p>
      {item.has_clip && <FollowupClip item={item} token={token} />}
      <div className="flex flex-wrap gap-2 mt-4">
        {!item.claimed_by_id ? <button disabled={busy === item.id} onClick={() => claim(item)} className="px-3 py-2 rounded bg-navy text-white text-sm disabled:opacity-50">{busy === item.id ? "Taking case…" : "I’m going"}</button>
          : item.claimed_by_id === user?.id && item.status === "needs_review" ? <>
            {item.possible_passenger && <button disabled={busy === item.id} onClick={() => resolve(item, "issue_challan")} className="px-3 py-2 rounded bg-red-700 text-white text-sm disabled:opacity-50">Confirm offence · issue challan</button>}
            {item.possible_passenger && <button disabled={busy === item.id} onClick={() => resolve(item, "valid_ticket")} className="px-3 py-2 rounded border text-sm disabled:opacity-50">Valid ticket found · dismiss</button>}
            {!item.possible_passenger && <button disabled={busy === item.id} onClick={() => resolve(item, "not_identified")} className="px-3 py-2 rounded border text-sm disabled:opacity-50">Person not identified · dismiss</button>}
          </> : <span className="text-xs text-slate-500 self-center">Another TC has taken this case.</span>}
      </div>
    </Card>)}</div>
  </main>;
}
