import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";

/** Bell with an unread count. Also shows a browser notification for new messages. */
export default function NotificationBell() {
  const { token } = useAuth();
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    let stop = false;
    const load = () =>
      request("/notifications", { token })
        .then((d) => {
          if (stop) return;
          setUnread(d.unread);
          const seenRaw = localStorage.getItem("armor_notif_seen");
          const maxId = d.items.reduce((m, n) => Math.max(m, n.id), 0);
          if (seenRaw !== null && "Notification" in window && Notification.permission === "granted") {
            d.items.filter((n) => n.id > Number(seenRaw) && !n.read).slice(0, 3)
              .forEach((n) => new Notification(n.title, { body: n.body }));
          }
          localStorage.setItem("armor_notif_seen", String(Math.max(maxId, Number(seenRaw || 0))));
        })
        .catch(() => {});
    load();
    const id = setInterval(load, 60000);
    window.addEventListener("armor:notifications-read", load);
    return () => {
      stop = true;
      clearInterval(id);
      window.removeEventListener("armor:notifications-read", load);
    };
  }, [token]);

  return (
    <Link to="/notifications" className="relative px-2 py-1 text-slate-200 hover:text-white" aria-label="Notifications">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
        <path d="M13.7 21a2 2 0 0 1-3.4 0" />
      </svg>
      {unread > 0 && (
        <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] rounded-full bg-amber text-navy text-[10px] font-bold flex items-center justify-center px-1">
          {unread > 9 ? "9+" : unread}
        </span>
      )}
    </Link>
  );
}
