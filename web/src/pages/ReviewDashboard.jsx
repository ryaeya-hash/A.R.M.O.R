import { useEffect, useState } from "react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import AuthImage from "../components/AuthImage.jsx";
import AuthVideo from "../components/AuthVideo.jsx";
import { Alert, Card } from "../components/ui.jsx";
import { CHALLAN_BADGE, fmtUtc, inr } from "../utils.js";

export default function ReviewDashboard() {
  const { token, user } = useAuth();
  const [tab, setTab] = useState("open");
  const [list, setList] = useState(null);
  const [sel, setSel] = useState(null);
  const [code, setCode] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadList = () => request("/review/complaints?status=open", { token }).then(setList).catch((e) => setError(e.message));
  useEffect(() => { loadList(); }, [token]);

  async function lookup(e) {
    e.preventDefault();
    setError("");
    try {
      setSel(await request("/review/challans/lookup?code=" + encodeURIComponent(code.trim()), { token }));
      setNote("");
    } catch (err) { setError(err.message); setSel(null); }
  }

  async function decide(decision) {
    setBusy(true); setError("");
    try {
      setSel(await request(`/review/challans/${sel.id}/decision`, { method: "POST", token, body: { decision, note } }));
      setNote("");
      loadList();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const tabClass = (n) => "px-4 py-2 text-sm font-semibold rounded-full border " + (tab === n ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300");
  const canDecide = sel && (sel.status === "unpaid" || sel.status === "disputed");
  const comp = sel?.complaint;

  return (
    <div className="max-w-6xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy mb-1">Challan disputes</h1>
      <p className="text-sm text-slate-500 mb-4">{user.role === "tc" ? "Ticket checker" : "Admin"}: {user.name}. Watch the clip, compare it with the registered photo, then decide.</p>
      {error && <Alert>{error}</Alert>}
      <div className="grid md:grid-cols-[300px_1fr] gap-5">
        <div>
          <div className="flex gap-2 mb-3">
            <button onClick={() => setTab("open")} className={tabClass("open")}>Open ({list?.length ?? 0})</button>
            <button onClick={() => setTab("lookup")} className={tabClass("lookup")}>Find by code</button>
          </div>
          {tab === "lookup" ? (
            <form onSubmit={lookup} className="space-y-2">
              <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="SR-C-80001"
                className="w-full rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber" />
              <button className="w-full rounded-md bg-navy text-white font-semibold py-2">Find challan</button>
              <p className="text-xs text-slate-500">Type the code from the passenger's note, or scan its QR code.</p>
            </form>
          ) : (
            <div className="space-y-2">
              {list?.length === 0 && <p className="text-sm text-slate-500">No open complaints.</p>}
              {list?.map((d) => (
                <button key={d.id} onClick={() => { setSel(d); setNote(""); setError(""); }}
                  className={"w-full text-left bg-white rounded-lg border p-3 " + (sel?.id === d.id ? "border-amber ring-2 ring-amber" : "border-slate-200 hover:border-navy")}>
                  <div className="font-semibold text-navy text-sm">{d.passenger.name}</div>
                  <div className="text-xs text-slate-500">{d.challan_code} · {d.title}</div>
                  <div className="text-xs mt-1"><span className={"rounded-full px-2 py-0.5 " + (d.complaint?.channel === "tc" ? "bg-amber/25 text-amber-dark" : "bg-slate-100 text-slate-600")}>{d.complaint?.channel === "tc" ? "Via TC note" : "Online"}</span></div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div>
          {!sel ? (
            <Card><p className="text-slate-500 text-sm">Select a complaint, or find a challan by its code.</p></Card>
          ) : (
            <Card className="space-y-4">
              <div className="flex justify-between items-start gap-3">
                <div>
                  <h2 className="text-xl font-bold text-navy">{sel.title}</h2>
                  <div className="text-sm text-slate-500">{sel.challan_code} · {inr(sel.total_due)} due · {fmtUtc(sel.occurred_at)}</div>
                </div>
                <span className={"text-xs rounded-full px-3 py-1 " + CHALLAN_BADGE[sel.status][1]}>{CHALLAN_BADGE[sel.status][0]}</span>
              </div>

              <div className="grid sm:grid-cols-[1fr_160px] gap-4">
                <div>
                  <div className="text-xs font-semibold text-slate-500 mb-1">CLIP FROM THE TRAIN</div>
                  {sel.has_clip && sel.evidence?.detected_by === "cctv" && user?.role !== "admin"
                    ? <div className="bg-slate-100 text-slate-500 text-sm p-6 rounded-lg">CCTV footage is private to admins. Review the complaint details with the passenger.</div>
                    : sel.has_clip ? <AuthVideo path={`/challans/${sel.id}/clip`} className="w-full rounded-lg" />
                      : <div className="bg-slate-100 text-slate-500 text-sm p-6 rounded-lg">No clip (detected from ticket and GPS data).</div>}
                </div>
                <div>
                  <div className="text-xs font-semibold text-slate-500 mb-1">REGISTERED PHOTO</div>
                  <AuthImage path={`/review/passengers/${sel.passenger.id}/photo`} className="w-full aspect-square object-cover rounded-lg" alt="Registered" />
                  <div className="text-sm mt-1 font-medium">{sel.passenger.name}</div>
                  <div className="text-xs text-slate-500">{sel.passenger.passenger_code}</div>
                </div>
              </div>

              <div className="text-sm bg-slate-50 rounded-md p-3">
                {sel.evidence?.description || sel.summary}<br />
                <span className="text-slate-500 text-xs">
                  {[sel.evidence?.line, sel.evidence?.train_number && `train #${sel.evidence.train_number}`, sel.evidence?.coach && `coach ${sel.evidence.coach}`, sel.evidence?.station,
                    sel.evidence?.detected_by === "cctv" && sel.evidence?.confidence ? `face match ${(sel.evidence.confidence * 100).toFixed(0)}%` : null].filter(Boolean).join(" · ")}
                </span>
              </div>

              {comp && (
                <div className="text-sm border-l-4 border-amber pl-3">
                  <div className="font-semibold text-navy">Passenger's complaint ({comp.channel === "tc" ? "via TC note" : "online"})</div>
                  <div className="text-slate-600">{comp.message || "No written message."}</div>
                  {comp.status !== "open" && <div className="mt-1">Decision: <b>{comp.status}</b>{comp.decision_note ? `. ${comp.decision_note}` : ""}</div>}
                </div>
              )}

              {canDecide ? (
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">Note to the passenger (required if you reject)</label>
                  <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000}
                    className="w-full rounded-md border border-slate-300 px-3 py-2 mb-3 focus:outline-none focus:ring-2 focus:ring-amber" />
                  <div className="grid grid-cols-2 gap-3">
                    <button disabled={busy} onClick={() => decide("accept")} className="rounded-md bg-green-600 text-white font-semibold py-2.5 hover:bg-green-700 disabled:opacity-50">Accept: cancel the challan</button>
                    <button disabled={busy} onClick={() => decide("reject")} className="rounded-md bg-red-600 text-white font-semibold py-2.5 hover:bg-red-700 disabled:opacity-50">Reject: challan stands</button>
                  </div>
                </div>
              ) : (
                <div className="text-sm text-slate-500">This challan is {sel.status}, so no further decision is needed.</div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
