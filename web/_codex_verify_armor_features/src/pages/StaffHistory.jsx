import { useEffect, useState } from "react";
import { openPdf, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Card, Alert } from "../components/ui.jsx";
import { fmtDateTime } from "../utils.js";

const ACTION = {
  LOGIN: "Logged in",
  REGISTER_PASSENGER: "Registered passenger",
  BOOK_TICKET: "Booked ticket",
  PRINT_TICKET: "Opened ticket PDF",
};

export default function StaffHistory() {
  const { token } = useAuth();
  const [tab, setTab] = useState("bookings");
  const [bookings, setBookings] = useState(null);
  const [audit, setAudit] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    request("/staff/bookings", { token }).then(setBookings).catch((e) => setError(e.message));
    request("/staff/audit", { token }).then(setAudit).catch((e) => setError(e.message));
  }, [token]);

  const tabClass = (name) =>
    "px-4 py-2 text-sm font-semibold rounded-full border " +
    (tab === name ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300");
  const utc = (s) => fmtDateTime(s + "Z");

  return (
    <div className="max-w-5xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy mb-4">Bookings and activity log</h1>
      <div className="flex gap-2 mb-4">
        <button onClick={() => setTab("bookings")} className={tabClass("bookings")}>My bookings</button>
        <button onClick={() => setTab("audit")} className={tabClass("audit")}>Activity log</button>
      </div>
      {error && <Alert>{error}</Alert>}
      <Card className="overflow-x-auto p-0">
        {tab === "bookings" ? (
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-slate-500">
              <tr><th className="p-3">Time</th><th className="p-3">Ticket</th><th className="p-3">Passenger</th><th className="p-3">Route</th><th className="p-3">Payment</th><th className="p-3">Given as</th><th className="p-3">Staff</th><th className="p-3"></th></tr>
            </thead>
            <tbody>
              {bookings?.length === 0 && <tr><td colSpan="8" className="p-4 text-slate-500">No bookings yet.</td></tr>}
              {bookings?.map((b) => (
                <tr key={b.ticket_id} className="border-t border-slate-100">
                  <td className="p-3 whitespace-nowrap">{utc(b.created_at)}</td>
                  <td className="p-3 font-semibold text-navy">{b.ticket_code}</td>
                  <td className="p-3">{b.passenger_name}<div className="text-xs text-slate-500">{b.passenger_code}</div></td>
                  <td className="p-3">{b.route}</td>
                  <td className="p-3 whitespace-nowrap">Rs. {b.fare} {b.payment_mode} ({b.payment_status})</td>
                  <td className="p-3">{b.delivery === "print" ? "Paper ticket" : "Online"}</td>
                  <td className="p-3">{b.staff_name}</td>
                  <td className="p-3"><button onClick={() => openPdf(b.ticket_id, token, { code: b.ticket_code }).catch((e) => setError(e.message))} className="text-navy underline">Reprint</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-slate-500"><tr><th className="p-3">Time</th><th className="p-3">Action</th><th className="p-3">Details</th></tr></thead>
            <tbody>
              {audit?.length === 0 && <tr><td colSpan="3" className="p-4 text-slate-500">Nothing logged yet.</td></tr>}
              {audit?.map((a) => (
                <tr key={a.id} className="border-t border-slate-100">
                  <td className="p-3 whitespace-nowrap">{utc(a.created_at)}</td>
                  <td className="p-3 font-medium">{ACTION[a.action] || a.action}</td>
                  <td className="p-3 text-slate-600">{a.details}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
