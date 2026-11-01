import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { openPdf, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Card, Alert } from "../components/ui.jsx";
import { fmtDateTime, ticketState } from "../utils.js";

const BADGE = {
  active: ["Location sharing ON", "bg-green-100 text-green-700"],
  upcoming: ["Starts soon", "bg-sky-100 text-sky-700"],
  expired: ["Expired", "bg-slate-100 text-slate-600"],
};

function TicketCard({ t, history, token }) {
  const state = ticketState(t);
  return (
    <Card className={"flex gap-4 items-center " + (history ? "opacity-90" : "")}>
      <QRCodeSVG value={t.ticket_code} size={88} fgColor={history ? "#64748b" : "#000000"} />
      <div className="text-sm">
        <div className="font-bold text-navy text-base">{t.ticket_code}</div>
        <div className="text-slate-700">{t.source} to {t.destination}</div>
        {t.change_station && <div className="text-xs text-sky-800">Single through-ticket · change at {t.change_station} · second train {t.second_dep_time}</div>}
        <div className="text-slate-500">
          {t.line ? `${t.line} · ` : ""}{t.dep_time ? `${t.dep_time} to ${t.arr_time} · ` : ""}{t.journey_date}
        </div>
        <div className="text-slate-500">{t.travel_class} · {t.ticket_type} · Rs. {t.fare}</div>
        {history ? (
          <div className="text-xs text-slate-500 mt-1">
            Booked {fmtDateTime(t.created_at + "Z")}
            {t.delete_on && <> · Removed automatically on <b>{new Date(t.delete_on).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })}</b></>}
          </div>
        ) : (
          <>
            {t.valid_until && <div className="text-xs text-slate-500">Valid until {fmtDateTime(t.valid_until)}</div>}
            <div className="text-xs text-amber-dark mt-1">Please board the train within 1 hour of booking.</div>
          </>
        )}
        <span className={"inline-block mt-1 text-xs rounded-full px-2 py-0.5 " + BADGE[state][1]}>{BADGE[state][0]}</span>
        {t.payment_mode === "cash" && <span className="inline-block mt-1 ml-1 text-xs rounded-full px-2 py-0.5 bg-amber/20 text-amber-dark">Counter ticket</span>}
        <div className="flex gap-3 mt-1">
          <button onClick={() => openPdf(t.id, token, { code: t.ticket_code })} className="text-xs text-navy underline">View / print PDF</button>
          <Link to={`/tickets/${t.id}/map`} className="text-xs text-navy font-semibold underline">Track on map</Link>
        </div>
      </div>
    </Card>
  );
}

export default function MyTickets() {
  const { token } = useAuth();
  const [tickets, setTickets] = useState(null);
  const [tab, setTab] = useState("current");
  const [error, setError] = useState("");

  useEffect(() => {
    request("/tickets/me", { token }).then(setTickets).catch((e) => setError(e.message));
  }, [token]);

  const current = (tickets || []).filter((t) => ticketState(t) !== "expired");
  const history = (tickets || []).filter((t) => ticketState(t) === "expired");
  const shown = tab === "current" ? current : history;

  const tabClass = (name) =>
    "px-4 py-2 text-sm font-semibold rounded-full border " +
    (tab === name ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300");

  return (
    <div className="max-w-5xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy mb-4">My tickets</h1>
      <div className="flex gap-2 mb-4">
        <button onClick={() => setTab("current")} className={tabClass("current")}>Current ({current.length})</button>
        <button onClick={() => setTab("history")} className={tabClass("history")}>History ({history.length})</button>
      </div>
      {tab === "history" && (
        <p className="text-xs text-slate-500 mb-4">
          Expired tickets stay here for 30 days and are then deleted automatically, along with their location logs.
        </p>
      )}
      {error && <Alert>{error}</Alert>}
      {tickets === null && !error && <p className="text-slate-500">Loading...</p>}
      {tickets && shown.length === 0 && (
        <Card>
          <p className="text-slate-600">
            {tab === "current" ? (
              <>No current tickets. <Link to="/book" className="text-navy font-semibold underline">Book one now</Link>.</>
            ) : (
              "No past tickets yet. Tickets move here once they expire."
            )}
          </p>
        </Card>
      )}
      <div className="grid sm:grid-cols-2 gap-4">
        {shown.map((t) => <TicketCard key={t.id} t={t} token={token} history={tab === "history"} />)}
      </div>
    </div>
  );
}
