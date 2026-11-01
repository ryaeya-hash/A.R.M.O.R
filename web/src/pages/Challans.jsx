import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Card } from "../components/ui.jsx";
import { CHALLAN_BADGE, dateUtc, fmtUtc, inr } from "../utils.js";

export default function Challans() {
  const { token } = useAuth();
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    request("/challans", { token }).then(setItems).catch((e) => setError(e.message));
  }, [token]);

  const open = (items || []).filter((c) => c.status === "unpaid" || c.status === "disputed");
  const totalDue = open.filter((c) => c.status === "unpaid").reduce((s, c) => s + c.total_due, 0);
  const overdue = open.filter((c) => c.status === "unpaid" && c.days_left <= 0).length;

  return (
    <div className="max-w-3xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy mb-1">My challans</h1>
      <p className="text-sm text-slate-500 mb-5">
        Fines for violations. Pay within 20 days to avoid late fees. You can complain within 30 days of the challan issue date if you think it is wrong.
      </p>
      {error && <Alert>{error}</Alert>}
      {items === null && !error && <p className="text-slate-500">Loading...</p>}
      {overdue > 0 && (
        <Alert>{overdue} challan(s) are overdue and a late fee has been added. Late fees keep being added every 20 days until you pay.</Alert>
      )}
      {totalDue > 0 && (
        <Card className="mb-5 flex justify-between items-center">
          <span className="text-slate-600">Total to pay now</span>
          <span className="text-2xl font-bold text-navy">{inr(totalDue)}</span>
        </Card>
      )}
      {items && items.length === 0 && (
        <Card><p className="text-slate-600">You have no challans. Keep it up!</p></Card>
      )}
      <div className="space-y-3">
        {items?.map((c) => {
          const [label, cls] = CHALLAN_BADGE[c.status];
          return (
            <Link key={c.id} to={`/challans/${c.id}`} className="block">
              <Card className="hover:border-navy transition">
                <div className="flex justify-between items-start gap-3">
                  <div>
                    <div className="font-bold text-navy">{c.title}</div>
                    <div className="text-xs text-slate-500">{c.challan_code} · {fmtUtc(c.occurred_at)}</div>
                  </div>
                  <span className={"text-xs rounded-full px-2 py-0.5 whitespace-nowrap " + cls}>{label}</span>
                </div>
                <div className="flex justify-between items-end mt-3 text-sm">
                  <div className="text-slate-600">
                    {c.status === "unpaid" && (c.days_left > 0 ? `Due ${dateUtc(c.due_date)} (${c.days_left} day${c.days_left === 1 ? "" : "s"} left)` : `Overdue since ${dateUtc(c.due_date)}`)}
                    {c.status === "disputed" && "Complaint under review. Late fees are paused."}
                    {c.status === "paid" && `Paid ${fmtUtc(c.paid_at)}`}
                    {c.status === "waived" && "Complaint accepted. Nothing to pay."}
                    {c.has_clip && <span className="ml-2 text-navy font-medium">· Video clip</span>}
                  </div>
                  <div className="text-right">
                    {c.late_periods > 0 && c.status === "unpaid" && <div className="text-xs text-red-600">incl. {c.late_periods} late fee(s)</div>}
                    <div className="text-lg font-bold text-navy">{c.status === "waived" ? "-" : inr(c.total_due)}</div>
                  </div>
                </div>
              </Card>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
