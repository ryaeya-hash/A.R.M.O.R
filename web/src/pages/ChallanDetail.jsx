import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import AuthVideo from "../components/AuthVideo.jsx";
import { Alert, Button, Card } from "../components/ui.jsx";
import { CHALLAN_BADGE, dateUtc, fmtUtc, inr } from "../utils.js";

const REASONS = {
  not_me: "The person in the clip is not me",
  valid_ticket: "I had a valid ticket",
  wrong_details: "The details (train, time, place) are wrong",
  other: "Something else",
};

function TcNote({ c, user }) {
  return (
    <Card className="border-2 border-dashed border-amber text-center">
      <div className="text-xs uppercase tracking-widest text-amber-dark font-bold">Show this to the ticket checker (TC)</div>
      <div className="text-3xl font-bold text-navy mt-2">{c.challan_code}</div>
      <div className="flex justify-center my-4"><QRCodeSVG value={c.challan_code} size={150} /></div>
      <div className="text-sm text-slate-700">
        <b>{user.name}</b> ({user.passenger_code}) says this challan is wrong:
      </div>
      <div className="text-sm text-slate-600 mt-1">{c.title} · violation {c.violation_code}</div>
      <p className="text-xs text-slate-500 mt-3">
        The TC can look up this code on their dashboard, watch the clip with you and decide on the spot.
        Keep this screen open or take a screenshot.
      </p>
    </Card>
  );
}

export default function ChallanDetail() {
  const { id } = useParams();
  const { token, user } = useAuth();
  const [c, setC] = useState(null);
  const [error, setError] = useState("");
  const [panel, setPanel] = useState(null); // "pay" | "dispute"
  const [method, setMethod] = useState("upi");
  const [reason, setReason] = useState("not_me");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => request(`/challans/${id}`, { token }).then(setC).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [id, token]);

  async function pay() {
    setBusy(true); setError("");
    try {
      await request(`/challans/${id}/pay`, { method: "POST", token, body: { method } });
      setPanel(null);
      window.dispatchEvent(new Event("armor:notifications-read"));
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function dispute(channel) {
    setBusy(true); setError("");
    try {
      await request(`/challans/${id}/dispute`, { method: "POST", token, body: { reason, message, channel } });
      setPanel(null);
      window.dispatchEvent(new Event("armor:notifications-read"));
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  if (!c) return <div className="max-w-3xl mx-auto mt-10 px-4">{error ? <Alert>{error}</Alert> : <p className="text-slate-500">Loading...</p>}</div>;

  const [label, cls] = CHALLAN_BADGE[c.status];
  const ev = c.evidence;
  const comp = c.complaint;
  const row = (k, v) => v ? <div className="flex justify-between gap-4 py-1 border-b border-slate-100 last:border-0"><span className="text-slate-500">{k}</span><span className="text-slate-800 text-right">{v}</span></div> : null;

  return (
    <div className="max-w-3xl mx-auto mt-8 px-4 pb-10 space-y-5">
      <Link to="/challans" className="text-sm text-navy underline">Back to challans</Link>
      <div className="flex justify-between items-start gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy">{c.title}</h1>
          <div className="text-sm text-slate-500">{c.challan_code} · violation {c.violation_code}</div>
        </div>
        <span className={"text-xs rounded-full px-3 py-1 whitespace-nowrap " + cls}>{label}</span>
      </div>
      {error && <Alert>{error}</Alert>}

      {c.status !== "paid" && c.status !== "waived" && <Alert>You can submit one complaint within 30 days of the challan issue date if you think this challan is incorrect.</Alert>}

      <Card>
        <h2 className="font-bold text-navy mb-3">What happened</h2>
        {c.has_clip
          ? <AuthVideo path={`/challans/${c.id}/clip`} className="w-full rounded-lg max-h-80 mb-4" />
          : <p className="text-sm text-slate-500 mb-3">No video clip is available for this violation.</p>}
        <div className="text-sm">
          {row("When", fmtUtc(c.occurred_at))}
          {row("Details", ev?.description || c.summary)}
          {row("Line / train", ev && [ev.line, ev.train_number && `#${ev.train_number}`].filter(Boolean).join(" "))}
          {row("Coach", ev?.coach)}
          {row("Station", ev?.station)}
          {row("Your ticket", ev?.ticket_code)}
          {row("Found by", ev && (ev.detected_by === "cctv"
            ? (ev.description?.startsWith("FACE-VERIFIED:")
              ? "Camera · matched to current registration photo"
              : ev.description?.startsWith("DEMO-MAPPED:")
                ? "Camera demo mapping (not face verified)"
                : `Camera${ev.confidence ? ` (face match ${(ev.confidence * 100).toFixed(0)}%)` : ""}`)
            : ev.detected_by === "gps" ? "Ticket and location check" : "Ticket checker"))}
        </div>
      </Card>

      <Card>
        <h2 className="font-bold text-navy mb-3">Amount</h2>
        <div className="text-sm">
          {row("Fine", inr(c.base_amount))}
          {c.late_periods > 0 && row(`Late fees (${c.late_periods} x ${inr(c.late_fee_each)})`, inr(c.late_fee_total))}
          <div className="flex justify-between pt-2 text-lg font-bold text-navy">
            <span>{c.status === "paid" ? "Paid" : c.status === "waived" ? "Total" : "Total due"}</span>
            <span>{c.status === "waived" ? "Rs. 0" : inr(c.total_due)}</span>
          </div>
        </div>
        {(c.status === "unpaid" || c.status === "disputed") && (
          <p className={"text-xs mt-3 " + (c.days_left <= 0 && c.status === "unpaid" ? "text-red-600" : "text-slate-500")}>
            {c.status === "disputed"
              ? "Late fees are paused while your complaint is reviewed."
              : c.days_left > 0
                ? `Pay by ${dateUtc(c.due_date)} (${c.days_left} day${c.days_left === 1 ? "" : "s"} left). After that, a late fee of ${inr(c.late_fee_each)} is added every 20 days until you pay.`
                : `Overdue. A late fee of ${inr(c.late_fee_each)} is added every 20 days until you pay.`}
          </p>
        )}
        {c.status === "paid" && (
          <div className="mt-3 rounded-md bg-green-50 border border-green-200 text-green-800 text-sm p-3">
            Paid on {fmtUtc(c.paid_at)} by {c.payment_method?.toUpperCase()}. Reference <b>{c.payment_ref}</b>.
          </div>
        )}
      </Card>

      {comp && (
        <Card>
          <h2 className="font-bold text-navy mb-2">Your complaint</h2>
          <div className="text-sm space-y-1">
            <div>
              Status:{" "}
              <b className={comp.status === "accepted" ? "text-green-700" : comp.status === "rejected" ? "text-red-600" : "text-sky-700"}>
                {comp.status === "open" ? "Waiting for review" : comp.status === "accepted" ? "Accepted: challan cancelled" : "Rejected"}
              </b>
            </div>
            <div className="text-slate-600">Sent to: {comp.channel === "tc" ? "the ticket checker on the train" : "the admin"} · {REASONS[comp.reason] || comp.reason}</div>
            {comp.message && <div className="text-slate-600">You wrote: "{comp.message}"</div>}
            {comp.decision_note && <div className="text-slate-800 mt-2 p-3 bg-slate-50 rounded-md">Decision note: {comp.decision_note}</div>}
          </div>
        </Card>
      )}
      {comp?.channel === "tc" && comp.status === "open" && <TcNote c={c} user={user} />}

      {c.status === "unpaid" && !panel && (
        <div className="grid grid-cols-2 gap-3">
          <Button onClick={() => { setPanel("pay"); setError(""); }}>Pay {inr(c.total_due)}</Button>
          <button onClick={() => { setPanel("dispute"); setError(""); }} className="rounded-md border border-navy text-navy font-semibold py-2.5">This is not right</button>
        </div>
      )}

      {panel === "pay" && (
        <Card>
          <h2 className="font-bold text-navy mb-1">Pay {inr(c.total_due)}</h2>
          <p className="text-xs text-amber-dark mb-3">Demo payment for the prototype: no real money moves and no card details are collected.</p>
          {[["upi", "UPI"], ["card", "Debit / credit card"], ["netbanking", "Net banking"]].map(([v, l]) => (
            <label key={v} className="flex gap-2 text-sm mb-2"><input type="radio" name="m" checked={method === v} onChange={() => setMethod(v)} />{l}</label>
          ))}
          <div className="grid grid-cols-2 gap-3 mt-3">
            <Button onClick={pay} disabled={busy}>{busy ? "Processing..." : "Confirm payment"}</Button>
            <button onClick={() => setPanel(null)} className="rounded-md border border-slate-300 text-slate-700 py-2.5">Cancel</button>
          </div>
        </Card>
      )}

      {panel === "dispute" && (
        <div className="space-y-4">
          <Card>
            <h2 className="font-bold text-navy mb-1">Option 1: complain online</h2>
            <p className="text-xs text-slate-500 mb-3">Goes to the admin, who watches the clip and decides. Late fees are paused meanwhile.</p>
            <label className="block mb-3">
              <span className="block text-sm font-medium text-slate-700 mb-1">What is wrong?</span>
              <select value={reason} onChange={(e) => setReason(e.target.value)} className="w-full rounded-md border border-slate-300 px-3 py-2 bg-white">
                {Object.entries(REASONS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </label>
            <label className="block mb-3">
              <span className="block text-sm font-medium text-slate-700 mb-1">Explain in a few words</span>
              <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={3} maxLength={1000}
                className="w-full rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber" />
            </label>
            <Button onClick={() => dispute("online")} disabled={busy}>{busy ? "Sending..." : "Send complaint to admin"}</Button>
          </Card>
          <Card>
            <h2 className="font-bold text-navy mb-1">Option 2: show it to a TC on the train</h2>
            <p className="text-xs text-slate-500 mb-3">
              Prefer to sort it out in person? You get a note with a code and QR. Show it to the ticket checker, who
              can open your case, watch the clip with you and decide on the spot.
            </p>
            <button onClick={() => dispute("tc")} disabled={busy} className="w-full rounded-md bg-amber text-navy font-semibold py-2.5 hover:bg-amber-dark disabled:opacity-50">
              {busy ? "Creating..." : "Create the note for the TC"}
            </button>
          </Card>
          <button onClick={() => setPanel(null)} className="text-sm text-slate-500 underline">Cancel</button>
        </div>
      )}
    </div>
  );
}
