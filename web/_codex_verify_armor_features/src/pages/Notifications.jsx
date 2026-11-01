import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Card } from "../components/ui.jsx";
import { fmtUtc } from "../utils.js";

export default function Notifications() {
  const { token } = useAuth();
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    request("/notifications", { token })
      .then(async (d) => {
        setItems(d.items);
        if (d.unread > 0) {
          await request("/notifications/read-all", { method: "POST", token });
          window.dispatchEvent(new Event("armor:notifications-read"));
        }
      })
      .catch((e) => setError(e.message));
  }, [token]);

  return (
    <div className="max-w-2xl mx-auto mt-8 px-4 pb-10">
      <h1 className="text-2xl font-bold text-navy mb-4">Notifications</h1>
      {error && <Alert>{error}</Alert>}
      {items === null && !error && <p className="text-slate-500">Loading...</p>}
      {items?.length === 0 && <Card><p className="text-slate-600">Nothing yet. Challan reminders and updates will show up here.</p></Card>}
      <div className="space-y-3">
        {items?.map((n) => (
          <Card key={n.id} className={"py-4 " + (n.read ? "" : "border-l-4 border-l-amber")}>
            <div className="flex justify-between gap-3">
              <div className="font-semibold text-navy">{n.title}</div>
              <div className="text-xs text-slate-400 whitespace-nowrap">{fmtUtc(n.created_at)}</div>
            </div>
            <p className="text-sm text-slate-600 mt-1">{n.body}</p>
            {n.challan_id && <Link to={`/challans/${n.challan_id}`} className="text-sm text-navy underline mt-2 inline-block">Open challan</Link>}
          </Card>
        ))}
      </div>
    </div>
  );
}
