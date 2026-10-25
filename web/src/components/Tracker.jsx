import { useEffect, useRef, useState } from "react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { fmtTime } from "../utils.js";

function notify(body) {
  try {
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification("A.R.M.O.R", { body });
    }
  } catch {
    /* notifications are optional */
  }
}

/** Shares the passenger's live location only while a ticket is valid, and tells them so. */
export default function Tracker() {
  const { token, user } = useAuth();
  const isPassenger = Boolean(token && user?.role === "passenger");
  const [tickets, setTickets] = useState([]);
  const [now, setNow] = useState(Date.now());
  const [gpsError, setGpsError] = useState("");
  const [lastPing, setLastPing] = useState(null);
  const watchId = useRef(null);
  const lastSent = useRef(0);
  const prevTracked = useRef(null);

  const load = () => {
    if (!isPassenger) return;
    request("/tickets/active", { token }).then(setTickets).catch(() => {});
  };

  useEffect(() => {
    if (!isPassenger) {
      setTickets([]);
      return;
    }
    load();
    const id = setInterval(load, 60000);
    window.addEventListener("armor:ticket-booked", load);
    return () => {
      clearInterval(id);
      window.removeEventListener("armor:ticket-booked", load);
    };
  }, [isPassenger, token]);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 15000);
    return () => clearInterval(id);
  }, []);

  const tracked = tickets
    .filter((t) => t.consent_gps && new Date(t.valid_from).getTime() <= now && now <= new Date(t.valid_until).getTime())
    .sort((a, b) => new Date(b.valid_until) - new Date(a.valid_until))[0];
  const needConsent = tickets.find((t) => !t.consent_gps && t.delivery === "online");
  const upcoming = tickets
    .filter((t) => t.consent_gps && new Date(t.valid_from).getTime() > now)
    .sort((a, b) => new Date(a.valid_from) - new Date(b.valid_from))[0];
  const trackedId = tracked?.id;

  useEffect(() => {
    if (!trackedId) return;
    if (!navigator.geolocation) {
      setGpsError("Your browser does not support GPS.");
      return;
    }
    setGpsError("");
    lastSent.current = 0;
    watchId.current = navigator.geolocation.watchPosition(
      (pos) => {
        setGpsError("");
        const t = Date.now();
        if (t - lastSent.current < 30000) return; // one update every 30 seconds
        lastSent.current = t;
        request("/gps/ping", {
          method: "POST",
          token,
          body: { ticket_id: trackedId, latitude: pos.coords.latitude, longitude: pos.coords.longitude },
        })
          .then(() => setLastPing(new Date()))
          .catch((e) => {
            if (/ended/i.test(e.message)) load();
          });
      },
      () => setGpsError("Location is blocked. Please allow location access so your ticket stays valid."),
      { enableHighAccuracy: true, maximumAge: 10000 }
    );
    notify(`Location sharing is ON for ticket ${tracked.ticket_code} until ${fmtTime(tracked.valid_until)}.`);
    return () => {
      if (watchId.current !== null) {
        navigator.geolocation.clearWatch(watchId.current);
        watchId.current = null;
      }
    };
  }, [trackedId, token]);

  useEffect(() => {
    if (prevTracked.current && !trackedId) {
      notify("Your ticket validity has ended. Location sharing is now OFF.");
      load();
    }
    prevTracked.current = trackedId;
  }, [trackedId]);

  async function allow(id) {
    try {
      if ("Notification" in window && Notification.permission === "default") await Notification.requestPermission();
      await request(`/tickets/${id}/consent`, { method: "POST", token });
      load();
    } catch {
      /* the banner stays so they can try again */
    }
  }

  if (!isPassenger) return null;

  if (needConsent && !tracked) {
    return (
      <div className="bg-amber text-navy text-sm">
        <div className="max-w-5xl mx-auto px-4 py-2 flex items-center justify-between gap-3 flex-wrap">
          <span>
            Ticket <b>{needConsent.ticket_code}</b> was booked for you at the counter. Allow location sharing until it
            expires at <b>{fmtTime(needConsent.valid_until)}</b>?
          </span>
          <button onClick={() => allow(needConsent.id)} className="rounded-md bg-navy text-white font-semibold px-3 py-1">
            Allow location sharing
          </button>
        </div>
      </div>
    );
  }

  if (tracked) {
    return (
      <div className={"text-sm text-white " + (gpsError ? "bg-red-600" : "bg-green-600")}>
        <div className="max-w-5xl mx-auto px-4 py-2">
          {gpsError ? (
            <span><b>Location problem:</b> {gpsError}</span>
          ) : (
            <span>
              <b>Location sharing is ON</b> for ticket {tracked.ticket_code} until{" "}
              <b>{fmtTime(tracked.valid_until)}</b>. It switches off automatically when your ticket expires.
              Keep this tab open.
              {lastPing && <span className="opacity-80"> Last update {lastPing.toLocaleTimeString()}.</span>}
            </span>
          )}
        </div>
      </div>
    );
  }
  if (upcoming) {
    return (
      <div className="bg-sky-700 text-white text-sm">
        <div className="max-w-5xl mx-auto px-4 py-2">
          Location sharing for ticket {upcoming.ticket_code} will start at <b>{fmtTime(upcoming.valid_from)}</b> and
          stop when the ticket expires at <b>{fmtTime(upcoming.valid_until)}</b>.
        </div>
      </div>
    );
  }
  return null;
}
