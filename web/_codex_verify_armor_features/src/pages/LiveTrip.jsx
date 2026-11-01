import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Card, Alert } from "../components/ui.jsx";

const REFRESH_MS = 10000;

function emojiIcon(emoji, size) {
  return L.divIcon({
    html: `<div style="font-size:${size}px;line-height:1;filter:drop-shadow(0 1px 2px rgba(0,0,0,.5))">${emoji}</div>`,
    className: "",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
}

// move a marker smoothly instead of jumping
function glide(marker, to, ms = 1500) {
  const from = marker.getLatLng();
  const start = performance.now();
  if (marker._glide) cancelAnimationFrame(marker._glide);
  const step = (now) => {
    const f = Math.min(1, (now - start) / ms);
    marker.setLatLng([from.lat + (to[0] - from.lat) * f, from.lng + (to[1] - from.lng) * f]);
    if (f < 1) marker._glide = requestAnimationFrame(step);
  };
  marker._glide = requestAnimationFrame(step);
}

function statusText(d) {
  if (d.journey && d.journey.ended) {
    return d.journey.kind === "early_exit"
      ? `You got off at ${d.journey.exit_station}. Location sharing has stopped and this ticket is now used.`
      : `You left the station at ${d.journey.exit_station}. Location sharing has stopped.`;
  }
  if (d.schedule_status === "waiting") return `The train has not left yet. First stop: ${d.next_station}.`;
  if (d.schedule_status === "running") return `The train is moving. Next station: ${d.next_station}.`;
  if (d.schedule_status === "arrived") return `The train has reached ${d.destination}.`;
  return "";
}

const btn =
  "rounded-md bg-white border border-slate-300 shadow px-3 py-1.5 text-sm font-semibold text-navy hover:bg-slate-50";

export default function LiveTrip() {
  const { id } = useParams();
  const { token } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [hint, setHint] = useState("");
  const mapDiv = useRef(null);
  const mapRef = useRef(null);
  const layers = useRef({});

  // fetch now and then every few seconds
  useEffect(() => {
    let stopped = false;
    async function load() {
      try {
        const d = await request(`/tickets/${id}/live`, { token });
        if (!stopped) { setData(d); setError(""); }
      } catch (e) {
        if (!stopped) setError(e.message);
      }
    }
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => { stopped = true; clearInterval(timer); };
  }, [id, token]);

  // create the map once
  useEffect(() => {
    const map = L.map(mapDiv.current).setView([19.07, 72.88], 11);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);
    mapRef.current = map;
    return () => { map.remove(); mapRef.current = null; layers.current = {}; };
  }, []);

  // draw the route once, then update the markers whenever new data arrives
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !data) return;
    const g = layers.current;
    if (!g.route && data.route.length) {
      const pts = data.route.map((s) => [s.lat, s.lon]);
      g.route = L.polyline(pts, { color: "#0b2545", weight: 5, opacity: 0.8 }).addTo(map);
      g.stations = data.route.map((s) =>
        L.circleMarker([s.lat, s.lon], { radius: 6, color: "#0b2545", weight: 2, fillColor: "#ffffff", fillOpacity: 1 })
          .bindTooltip(`${s.name} · ${s.time}`).addTo(map));
      map.fitBounds(g.route.getBounds(), { padding: [40, 40] });
    }
    (g.stations || []).forEach((m, i) =>
      m.setStyle({ fillColor: data.route[i] && data.route[i].passed ? "#f5a623" : "#ffffff" }));

    if (data.train) {
      const p = [data.train.lat, data.train.lon];
      if (!g.train) g.train = L.marker(p, { icon: emojiIcon("🚆", 32), zIndexOffset: 1000 }).bindTooltip("Train (from timetable)").addTo(map);
      else glide(g.train, p);
    }
    if (data.me) {
      const p = [data.me.lat, data.me.lon];
      if (!g.me) g.me = L.marker(p, { icon: emojiIcon("📍", 28), zIndexOffset: 900 }).bindTooltip("You (phone location)").addTo(map);
      else glide(g.me, p);
    } else if (g.me) {
      map.removeLayer(g.me);
      g.me = null;
    }

    // where location sharing started (where the ticket was booked)
    if (data.started) {
      const p = [data.started.lat, data.started.lon];
      if (!g.start) {
        g.start = L.marker(p, { icon: emojiIcon("🟢", 22), zIndexOffset: 500 })
          .bindTooltip("Location sharing started here", { permanent: true, direction: "top", offset: [0, -10] })
          .addTo(map);
      } else {
        g.start.setLatLng(p);
      }
    }
    // where location sharing ended (where the passenger left the station)
    if (data.ended) {
      const p = [data.ended.lat, data.ended.lon];
      if (!g.end) {
        g.end = L.marker(p, { icon: emojiIcon("🔴", 22), zIndexOffset: 500 })
          .bindTooltip("Location sharing ended here", { permanent: true, direction: "top", offset: [0, -10] })
          .addTo(map);
      } else {
        g.end.setLatLng(p);
      }
    } else if (g.end) {
      map.removeLayer(g.end);
      g.end = null;
    }
  }, [data]);

  // jump back to the passenger's own location
  function findMe() {
    const map = mapRef.current;
    const g = layers.current;
    if (!map) return;
    if (g.me) {
      setHint("");
      map.setView(g.me.getLatLng(), Math.max(map.getZoom(), 15), { animate: true });
    } else {
      setHint("Your location is not available yet. Showing the whole route instead.");
      showRoute(false);
    }
  }

  // zoom out so the whole route is visible again
  function showRoute(clearHint = true) {
    const map = mapRef.current;
    const g = layers.current;
    if (!map || !g.route) return;
    if (clearHint) setHint("");
    map.fitBounds(g.route.getBounds(), { padding: [40, 40] });
  }

  return (
    <div className="max-w-6xl mx-auto mt-6 px-4 pb-10">
      <Link to="/tickets" className="text-sm text-navy underline">&larr; Back to my tickets</Link>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      <div className="grid md:grid-cols-2 gap-4 mt-3">
        <Card>
          {!data ? (
            <p className="text-slate-500">Loading...</p>
          ) : (
            <>
              <div className="text-xs text-slate-500">{data.line} line · {data.journey_date}</div>
              <h1 className="text-2xl font-bold text-navy">{data.source} to {data.destination}</h1>
              <div className="text-sm text-slate-600 mb-3">Ticket {data.ticket_code}</div>
              <div className="rounded-md bg-sky-50 border border-sky-200 text-sky-900 text-sm px-3 py-2 mb-2">
                {statusText(data)}
              </div>
              <div className="rounded-md bg-amber/10 border border-amber/40 text-sm text-slate-700 px-3 py-2 mb-4">
                Please board the train within 1 hour of booking. Your location is switched off when you leave the station.
              </div>
              <ol className="relative border-l-2 border-slate-200 ml-2 space-y-3">
                {data.route.map((s, i) => (
                  <li key={s.name + i} className="ml-4">
                    <span className={"absolute -left-[7px] w-3 h-3 rounded-full border-2 " +
                      (s.passed ? "bg-amber border-amber" : "bg-white border-navy")} />
                    <div className={"text-sm " + (s.passed ? "text-slate-400" : "text-slate-800 font-medium")}>
                      {s.name} <span className="text-xs text-slate-500">{s.time}</span>
                    </div>
                  </li>
                ))}
              </ol>
              <p className="text-xs text-slate-500 mt-4">
                🚆 The train position is estimated from the timetable (sample data).
                {data.me ? " 📍 Your own location is shown from your shared GPS." : " 📍 Your location appears here while sharing is on."}
                {" 🟢 Sharing started here. 🔴 Sharing ended here."}
              </p>
            </>
          )}
        </Card>
        <div>
          <div className="relative">
            <div ref={mapDiv} className="w-full rounded-xl border border-slate-200 overflow-hidden"
              style={{ height: 520, isolation: "isolate" }} />
            <div className="absolute top-3 right-3 flex flex-col gap-2" style={{ zIndex: 1000 }}>
              <button type="button" onClick={findMe} className={btn}>📍 Find me</button>
              <button type="button" onClick={() => showRoute()} className={btn}>🗺️ Show route</button>
            </div>
          </div>
          {hint && <p className="text-xs text-slate-600 mt-2">{hint}</p>}
        </div>
      </div>
    </div>
  );
}
