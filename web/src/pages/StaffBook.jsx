import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { openPdf, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import AuthImage from "../components/AuthImage.jsx";
import TrainSearch from "../components/TrainSearch.jsx";
import { Card, Select, Button, Alert } from "../components/ui.jsx";
import { fmtDateTime } from "../utils.js";

export default function StaffBook() {
  const { id } = useParams();
  const { token } = useAuth();
  const location = useLocation();
  const [passenger, setPassenger] = useState(null);
  const [pick, setPick] = useState(null);
  const [travelClass, setTravelClass] = useState("second");
  const [ticketType, setTicketType] = useState("one-way");
  const [cash, setCash] = useState(false);
  const [delivery, setDelivery] = useState("print");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [ticket, setTicket] = useState(null);

  useEffect(() => {
    request(`/staff/passengers/${id}`, { token }).then((p) => {
      setPassenger(p);
      setDelivery(p.email ? "online" : "print");
    }).catch((e) => setError(e.message));
  }, [id, token]);

  const noOnline = passenger && !passenger.email;
  const s = pick?.service;
  const fare = s ? (travelClass === "first" ? s.fare_first : s.fare_second) * (ticketType === "return" ? 2 : 1) : 0;

  async function onIssue() {
    setError("");
    if (!s) return setError("Select a train first.");
    if (!cash) return setError("Confirm that you have received the cash.");
    setLoading(true);
    try {
      const t = await request("/staff/tickets", {
        method: "POST", token,
        body: {
          passenger_id: Number(id), train_id: s.train_id, source: pick.from, destination: pick.to,
          journey_date: pick.date, travel_class: travelClass, ticket_type: ticketType,
          cash_received: true, delivery,
          second_train_id: pick.through ? pick.leg2.train_id : null,
          change_station: pick.through ? pick.change_station : null,
        },
      });
      setTicket(t);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function pdf(download) {
    try { await openPdf(ticket.id, token, { download, code: ticket.ticket_code }); } catch (e) { setError(e.message); }
  }

  const header = passenger && (
    <Card className="flex items-center gap-4 py-4 mb-6">
      <AuthImage path={`/staff/passengers/${passenger.id}/photo`} className="w-16 h-16 rounded-full object-cover border-2 border-amber" alt={passenger.name} />
      <div className="text-sm">
        <div className="font-bold text-navy text-lg">{passenger.name}</div>
        <div className="text-slate-600">{passenger.passenger_code} · {passenger.phone}</div>
        <div className="text-xs text-slate-500">Check the photo matches the person at the counter.</div>
      </div>
    </Card>
  );

  if (ticket) {
    return (
      <div className="max-w-md mx-auto mt-8 px-4 pb-10">
        <Card className="text-center">
          <div className="text-green-600 font-semibold mb-1">Ticket issued</div>
          <h1 className="text-2xl font-bold text-navy">{ticket.ticket_code}</h1>
          <div className="flex justify-center my-4"><QRCodeSVG value={ticket.ticket_code} size={150} /></div>
          <p className="font-medium text-slate-700">{ticket.source} to {ticket.destination}</p>
          <p className="text-sm text-slate-500">{ticket.line} · {ticket.dep_time} to {ticket.arr_time} · {ticket.journey_date}</p>
          {ticket.change_station && <p className="text-sm text-slate-700 mt-1">One ticket via <b>{ticket.change_station}</b>. Second train departs at {ticket.second_dep_time}.</p>}
          <p className="text-sm text-slate-500">{ticket.travel_class} · {ticket.ticket_type}</p>
          <p className="text-lg font-semibold mt-2">Cash collected: Rs. {ticket.fare}</p>
          <p className="text-xs text-slate-500">Valid until {fmtDateTime(ticket.valid_until)}</p>
          <div className={"mt-4 rounded-md border text-sm p-3 text-left " + (ticket.delivery === "print" ? "bg-amber/10 border-amber/40 text-slate-800" : "bg-green-50 border-green-200 text-green-800")}>
            {ticket.delivery === "print"
              ? "Print this ticket and hand it to the passenger. Printed tickets do not use location sharing."
              : "This ticket is now in the passenger's online account. They will be asked to allow location sharing in the app."}
          </div>
          {error && <div className="mt-3"><Alert>{error}</Alert></div>}
          <div className="grid grid-cols-2 gap-2 mt-5">
            <button onClick={() => pdf(false)} className="rounded-md bg-navy text-white py-2 font-semibold">Print ticket</button>
            <button onClick={() => pdf(true)} className="rounded-md border border-navy text-navy py-2 font-semibold">Download PDF</button>
            <button onClick={() => { setTicket(null); setCash(false); setPick(null); }} className="rounded-md border border-slate-300 text-slate-700 py-2">Book another</button>
            <Link to="/staff" className="rounded-md border border-slate-300 text-slate-700 py-2 text-center">Back to dashboard</Link>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto mt-8 px-4 pb-10">
      {location.state?.justRegistered && <Alert type="success">Passenger registered. You can now issue their ticket.</Alert>}
      {header}
      <div className="grid md:grid-cols-2 gap-6">
      <TrainSearch onPick={(p) => { setPick(p); if (p?.through) setTicketType("one-way"); }} />
        <div>
          <h2 className="text-2xl font-bold text-navy mb-4">Issue ticket</h2>
          <Card>
            {error && <Alert>{error}</Alert>}
            {!s ? (
              <p className="text-slate-500 text-sm">Search and select a train to continue.</p>
            ) : (
              <div>
                <div className="mb-4 text-sm">
                  <span className="font-semibold text-navy">{pick.from} to {pick.to}</span>
                  <div className="text-slate-600">{pick.line} · {s.departure} to {s.arrival} · {pick.date}</div>
                </div>
                <Select label="Class" value={travelClass} onChange={(e) => setTravelClass(e.target.value)}>
                  <option value="second">Second class</option>
                  <option value="first">First class</option>
                </Select>
                {!pick.through && <Select label="Ticket type" value={ticketType} onChange={(e) => setTicketType(e.target.value)}>
                  <option value="one-way">One-way</option>
                  <option value="return">Return</option>
                </Select>}
                {pick.through && <div className="mb-4 rounded-md bg-sky-50 border border-sky-200 text-sm text-sky-900 p-3">Single through-ticket via <b>{pick.change_station}</b>; change to train #{pick.leg2.number} at {pick.leg2.departure}.</div>}

                <fieldset className="mb-4">
                  <legend className="text-sm font-medium text-slate-700 mb-1">How does the passenger get the ticket?</legend>
                  <label className={"flex gap-2 text-sm mb-1 " + (noOnline ? "text-slate-400" : "")}>
                    <input type="radio" name="delivery" value="online" disabled={noOnline} checked={delivery === "online"} onChange={() => setDelivery("online")} />
                    <span>Send to their online account (has a smartphone)</span>
                  </label>
                  <label className="flex gap-2 text-sm">
                    <input type="radio" name="delivery" value="print" checked={delivery === "print"} onChange={() => setDelivery("print")} />
                    <span>Print a paper ticket (no smartphone)</span>
                  </label>
                  {noOnline && <p className="text-xs text-slate-500 mt-1">This passenger has no email, so they have no online login. A printed ticket is the option.</p>}
                </fieldset>

                <div className="flex justify-between items-center mb-3 text-lg">
                  <span className="text-slate-600">Cash to collect</span>
                  <span className="font-bold text-navy">Rs. {fare.toFixed(2)}</span>
                </div>
                <label className="flex gap-2 items-start text-sm text-slate-700 mb-4 p-3 rounded-md bg-amber/10 border border-amber/40">
                  <input type="checkbox" checked={cash} onChange={(e) => setCash(e.target.checked)} className="mt-1" />
                  <span>I have received <b>Rs. {fare.toFixed(2)}</b> in cash from the passenger.</span>
                </label>
                <Button onClick={onIssue} disabled={loading}>{loading ? "Issuing..." : "Confirm and issue ticket"}</Button>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
