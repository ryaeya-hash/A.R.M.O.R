import { useState } from "react";
import { Link } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import TrainSearch from "../components/TrainSearch.jsx";
import { Card, Select, Button, Alert } from "../components/ui.jsx";
import { fmtDateTime } from "../utils.js";

function getLocation() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("Your browser does not support GPS."));
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
      () => reject(new Error("GPS permission is required to book a ticket. Please allow location access and try again.")),
      { enableHighAccuracy: true, timeout: 15000 }
    );
  });
}

export default function Book() {
  const { token } = useAuth();
  const [pick, setPick] = useState(null);
  const [travelClass, setTravelClass] = useState("second");
  const [ticketType, setTicketType] = useState("one-way");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [ticket, setTicket] = useState(null);

  const s = pick?.service;
  const fare = s ? (travelClass === "first" ? s.fare_first : s.fare_second) * (ticketType === "return" ? 2 : 1) : 0;

  async function onBook() {
    setError("");
    if (!s) return setError("Please select a train.");
    if (!consent) return setError("Please tick the box to agree to location sharing.");
    setLoading(true);
    try {
      if ("Notification" in window && Notification.permission === "default") {
        await Notification.requestPermission();
      }
      const loc = await getLocation();
      const t = await request("/tickets", {
        method: "POST", token,
        body: {
          train_id: s.train_id, source: pick.from, destination: pick.to, journey_date: pick.date,
          travel_class: travelClass, ticket_type: ticketType, consent_gps: true, ...loc,
          second_train_id: pick.through ? pick.leg2.train_id : null,
          change_station: pick.through ? pick.change_station : null,
        },
      });
      setTicket(t);
      window.dispatchEvent(new Event("armor:ticket-booked"));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  if (ticket) {
    return (
      <div className="max-w-md mx-auto mt-10 px-4">
        <Card className="text-center">
          <div className="text-green-600 font-semibold mb-2">Booking confirmed</div>
          <h1 className="text-2xl font-bold text-navy">{ticket.ticket_code}</h1>
          <div className="flex justify-center my-4"><QRCodeSVG value={ticket.ticket_code} size={160} /></div>
          <p className="text-slate-700 font-medium">{ticket.source} to {ticket.destination}</p>
          <p className="text-sm text-slate-500">{ticket.line} · {ticket.dep_time} to {ticket.arr_time} · {ticket.journey_date}</p>
          {ticket.change_station && <p className="text-sm text-slate-700 mt-1">One ticket via <b>{ticket.change_station}</b>. Change trains there; second train leaves at {ticket.second_dep_time}.</p>}
          <p className="text-sm text-slate-500">{ticket.travel_class} class · {ticket.ticket_type}</p>
          <p className="text-lg font-semibold mt-2">Fare paid: Rs. {ticket.fare}</p>
          <div className="mt-4 rounded-md bg-amber/10 border border-amber/40 text-slate-800 text-sm p-3 text-left">
            <b>Please board the train within 1 hour of booking.</b>
          </div>
          <div className="mt-3 rounded-lg border-2 border-red-500 bg-red-50 text-red-800 text-sm p-3 text-left">
            <b>Do not switch off location sharing during your journey.</b> If you do, you will get a{" "}
            <b>challan of Rs 10</b>.
          </div>
          <div className="mt-3 rounded-md bg-green-50 border border-green-200 text-green-800 text-sm p-3 text-left">
            <b>Location sharing</b> is on from <b>{fmtDateTime(ticket.valid_from)}</b>. It will be switched off when you
            leave the station at the end of your journey. Keep this tab open while you travel. (As a safety limit,
            sharing also stops when your ticket expires at <b>{fmtDateTime(ticket.valid_until)}</b>.)
          </div>
          <div className="flex gap-2 mt-6">
            <Link to="/tickets" className="flex-1 rounded-md bg-navy text-white py-2 font-semibold">My Tickets</Link>
            <button onClick={() => { setTicket(null); setPick(null); setConsent(false); }} className="flex-1 rounded-md border border-navy text-navy py-2 font-semibold">
              Book another
            </button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto mt-8 px-4 pb-10 grid md:grid-cols-2 gap-6">
      <TrainSearch onPick={(p) => { setPick(p); if (p?.through) setTicketType("one-way"); }} />
      <div>
        <h2 className="text-2xl font-bold text-navy mb-4">Book your ticket</h2>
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
                <option value="one-way">One-way (valid until 1 hour after arrival)</option>
                <option value="return">Return (valid for the whole day)</option>
              </Select>}
              {pick.through && <div className="mb-4 rounded-md bg-sky-50 border border-sky-200 text-sm text-sky-900 p-3">Single through-ticket via <b>{pick.change_station}</b>; change to train #{pick.leg2.number} at {pick.leg2.departure}. GPS checks follow both legs.</div>}
              <div className="flex justify-between items-center mb-4 text-lg">
                <span className="text-slate-600">Total fare</span>
                <span className="font-bold text-navy">Rs. {fare.toFixed(2)}</span>
              </div>
              <div className="mb-4 rounded-md bg-slate-50 border border-slate-200 text-sm text-slate-700 p-3">
                <b>Note:</b> please board the train within 1 hour of booking.
              </div>
              <div className="mb-4 rounded-lg border-2 border-red-500 bg-red-50 p-4">
                <div className="text-red-700 font-bold text-base mb-1">⚠ Important: do not switch off your location</div>
                <p className="text-red-800 text-sm">
                  If you switch off location sharing during your journey, you will get a <b>challan of Rs 10</b>.
                </p>
              </div>
              <div className="mb-4 rounded-md bg-slate-50 border border-slate-200 p-3 text-sm text-slate-700">
                <div className="font-semibold text-navy mb-1">🔒 Your privacy and safety</div>
                <ul className="list-disc pl-5 space-y-1">
                  <li>We do <b>not</b> track you all the time. Your location is shared only from up to 1 hour before
                    your train until you leave the station at the end of your journey.</li>
                  <li>It is used only to check your ticket against your journey.</li>
                  <li>Only authorised A.R.M.O.R officials can see it.</li>
                  <li>It is deleted 30 days after your ticket expires, unless it is evidence for a challan.</li>
                </ul>
              </div>
              <label className="flex gap-2 items-start text-sm text-slate-700 mb-4 p-3 rounded-md bg-amber/10 border border-amber/40">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />
                <span>
                  I agree to share my live location while I travel. It will be switched off when I leave the station
                  at the end of my journey. I understand that switching it off during my journey gives me a challan
                  of Rs 10.
                </span>
              </label>
              <Button onClick={onBook} disabled={loading}>{loading ? "Booking..." : "Pay and book"}</Button>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
