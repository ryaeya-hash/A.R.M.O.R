import { useEffect, useState } from "react";
import { request } from "../api.js";
import { Select, Button, Alert } from "./ui.jsx";
import { localISO, nowHHMM } from "../utils.js";

const TYPE = {
  ac: ["AC", "bg-sky-100 text-sky-700"],
  fast: ["Fast", "bg-amber/30 text-amber-dark"],
  slow: ["Slow", "bg-slate-100 text-slate-600"],
};

const SERVICES = [
  ["", "All trains"],
  ["fast", "⚡ Fast"],
  ["ac", "❄ AC"],
  ["slow", "Slow"],
];

function stationMatches(s, q) {
  if (!q) return true;
  return (
    s.name.toLowerCase().includes(q) ||
    (s.code && s.code.toLowerCase().startsWith(q)) ||
    s.aliases.some((a) => a.toLowerCase().includes(q))
  );
}

function findStation(stations, text) {
  const t = text.trim().toLowerCase();
  if (!t) return null;
  return (
    stations.find(
      (s) =>
        s.name.toLowerCase() === t ||
        (s.code && s.code.toLowerCase() === t) ||
        s.aliases.some((a) => a.toLowerCase() === t)
    ) || null
  );
}

/** Type a station name or its code (for example Thane or TNA) and pick it from the list. */
function StationInput({ label, value, stations, onChange, hint }) {
  const [text, setText] = useState(value);
  const [open, setOpen] = useState(false);

  useEffect(() => { setText(value); }, [value]);

  const q = text.trim().toLowerCase();
  const untouched = q === value.toLowerCase();
  const list = open ? stations.filter((s) => untouched || stationMatches(s, q)) : [];

  function pick(s) {
    if (s.name !== value) onChange(s.name);
    setText(s.name);
    setOpen(false);
  }

  function onBlur() {
    setTimeout(() => {
      setOpen(false);
      const exact = findStation(stations, text);
      if (exact) {
        if (exact.name !== value) onChange(exact.name);
        setText(exact.name);
      } else {
        setText(value);
      }
    }, 150);
  }

  return (
    <label className="block mb-4 relative">
      <span className="block text-sm font-medium text-slate-700 mb-1">{label}</span>
      <input
        type="text"
        value={text}
        placeholder="Station name or code, e.g. TNA"
        autoComplete="off"
        onChange={(e) => { setText(e.target.value); setOpen(true); }}
        onFocus={(e) => { e.target.select(); setOpen(true); }}
        onBlur={onBlur}
        onKeyDown={(e) => {
          if (e.key === "Enter" && open && list.length > 0 && !untouched) {
            e.preventDefault();
            pick(list[0]);
          }
        }}
        className="w-full rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber"
      />
      {hint && <span className="block text-xs text-slate-500 mt-1">{hint}</span>}
      {open && (
        <ul className="absolute z-20 left-0 right-0 mt-1 max-h-60 overflow-y-auto bg-white border border-slate-300 rounded-md shadow-lg">
          {list.length === 0 && <li className="px-3 py-2 text-sm text-slate-500">No station found</li>}
          {list.map((s) => (
            <li key={s.name}>
              <button type="button" onMouseDown={(e) => { e.preventDefault(); pick(s); }}
                className="w-full text-left px-3 py-2 text-sm hover:bg-amber/20">
                <span className="font-medium text-navy">{s.name}</span>
                {s.code && <span className="ml-2 text-xs font-semibold text-slate-500">{s.code}</span>}
                <span className="block text-xs text-slate-500">{s.lines.join(", ")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </label>
  );
}

/** Pick stations, date and a train on any line. Calls onPick({service, line, from, to, date}) or onPick(null). */
export default function TrainSearch({ onPick }) {
  const [stations, setStations] = useState([]);
  const [lineNames, setLineNames] = useState([]);
  const [line, setLine] = useState("");            // "" = any line; otherwise the To box shows only this line's stations
  const [service, setService] = useState("");      // "" = all trains, or fast / ac / slow
  const [from, setFrom] = useState("Thane");
  const [to, setTo] = useState("CSMT");
  const [date, setDate] = useState(localISO());
  const [after, setAfter] = useState(nowHHMM());
  const [results, setResults] = useState(null);
  const [searched, setSearched] = useState(null);  // the stations the results are for
  const [conn, setConn] = useState(null);          // change-trains suggestions
  const [throughResults, setThroughResults] = useState([]);
  const [selected, setSelected] = useState(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");

  const tomorrow = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return localISO(d); })();

  useEffect(() => {
    request("/local/stations").then(setStations).catch((e) => setError(e.message));
    request("/local/lines").then((d) => setLineNames(Object.keys(d))).catch(() => {});
  }, []);

  // From: every station. To: only the stations of the chosen line (or every station when no line is chosen).
  const toStations = line ? stations.filter((s) => s.lines.includes(line)) : stations;
  const onLine = (name, ln) => Boolean(stations.find((s) => s.name === name && s.lines.includes(ln)));

  function reset() {
    setResults(null);
    setConn(null);
    setThroughResults([]);
    setSelected(null);
    onPick(null);
  }

  function chooseLine(n) {
    setLine(n);
    reset();
    if (n && to && !onLine(to, n)) setTo("");     // the old To station is not on this line: choose again
  }

  function swap() {
    const f = to;
    const t = from;
    setFrom(f);
    setTo(t);
    if (line && !onLine(t, line)) setLine("");
    reset();
  }

  async function runSearch(f = from, t = to, svc = service) {
    setError("");
    if (!f || !t) return setError("Choose both stations.");
    if (f === t) return setError("Choose two different stations.");
    setService(svc);
    setSearching(true);
    reset();
    try {
      const p = new URLSearchParams({ from_station: f, to_station: t, journey_date: date, after });
      if (line && onLine(f, line)) p.set("line", line);   // only filter by line when you start on that line too
      if (svc) p.set("service", svc);
      const res = await request("/local/search?" + p.toString());
      setSearched({ from: f, to: t });
      setResults(res);
      if (res.length === 0) {
        const c = await request("/local/connections?" + new URLSearchParams({ from_station: f, to_station: t }).toString());
        setConn(c);
        if (!c.direct) {
          const tr = await request("/local/through-search?" + new URLSearchParams({ from_station: f, to_station: t, journey_date: date, after }).toString());
          setThroughResults(tr);
        }
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  function onSearch(e) {
    e.preventDefault();
    runSearch();
  }

  function searchLeg(f, t) {
    setFrom(f);
    setTo(t);
    runSearch(f, t);
  }

  function choose(r) {
    setSelected(r);
    onPick({ service: r, line: r.line, from: searched.from, to: searched.to, date });
  }

  function chooseThrough(r) {
    setSelected(null);
    onPick({ through: true, service: {
      train_id: r.leg1.train_id, departure: r.leg1.departure, arrival: r.leg2.arrival,
      line: `${r.leg1.line} + ${r.leg2.line}`, fare_second: r.fare_second, fare_first: r.fare_first,
    }, leg2: r.leg2, change_station: r.change_station, from: searched.from, to: searched.to, date });
  }

  const chip = (active) =>
    "px-3 py-1.5 rounded-full text-sm font-medium border " +
    (active ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300");

  return (
    <div>
      <h2 className="text-2xl font-bold text-navy mb-1">Find a local train</h2>
      <p className="text-xs text-amber-dark mb-4">Sample timetable for the prototype, not the official Mumbai local schedule.</p>

      <div className="text-sm font-medium text-slate-700 mb-1">I am travelling to a station on the</div>
      <div className="flex gap-2 mb-1 flex-wrap">
        <button type="button" onClick={() => chooseLine("")} className={chip(line === "")}>Any line</button>
        {lineNames.map((n) => (
          <button key={n} type="button" onClick={() => chooseLine(n)} className={chip(line === n)}>{n}</button>
        ))}
      </div>
      <p className="text-xs text-slate-500 mb-4">
        The <b>From</b> box has every station. The <b>To</b> box shows only the stations of the line you pick here.
      </p>

      {error && <Alert>{error}</Alert>}
      <form onSubmit={onSearch}>
        <div className="grid grid-cols-2 gap-3">
          <StationInput label="From" value={from} stations={stations} onChange={(v) => { setFrom(v); reset(); }} />
          <StationInput label="To" value={to} stations={toStations}
            hint={line ? `${line} line stations only` : ""}
            onChange={(v) => { setTo(v); reset(); }} />
        </div>
        <button type="button" onClick={swap} className="text-sm text-navy underline mb-3">Swap stations</button>
        <div className="grid grid-cols-2 gap-3">
          <Select label="Date" value={date} onChange={(e) => { setDate(e.target.value); setAfter(e.target.value === localISO() ? nowHHMM() : "00:00"); reset(); }}>
            <option value={localISO()}>Today</option>
            <option value={tomorrow}>Tomorrow</option>
          </Select>
          <label className="block mb-4">
            <span className="block text-sm font-medium text-slate-700 mb-1">Departing after</span>
            <input type="time" value={after} onChange={(e) => setAfter(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber" />
          </label>
        </div>
        <Button type="submit" disabled={searching}>{searching ? "Searching..." : "Find trains"}</Button>
      </form>

      {searched && (
        <div className="mt-5">
          <div className="text-sm font-medium text-slate-700 mb-1">
            Train type · {searched.from} → {searched.to}
          </div>
          <div className="flex gap-2 flex-wrap">
            {SERVICES.map(([v, label]) => (
              <button key={v || "all"} type="button" disabled={searching}
                onClick={() => runSearch(searched.from, searched.to, v)}
                className={chip(service === v)}>
                {label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-3 mt-4">
        {results && results.length === 0 && conn && conn.direct && (
          <p className="text-slate-500 text-sm">
            No trains found for this time or train type. Try <b>All trains</b>, an earlier time, or tomorrow.
          </p>
        )}
        {results && results.length === 0 && conn && !conn.direct && (
          <div className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-sm text-sky-900">
            <div className="font-semibold mb-1">No direct train from {conn.from} to {conn.to}.</div>
            {conn.options.length === 0 ? (
              <p>No route was found with up to 2 changes in the sample network.</p>
            ) : (
              <>
                <p className="mb-3">You need to change trains. You can book separate tickets, or select a single through-ticket below when a suitable connection is available.</p>
                {conn.options.map((o, i) => (
                  <div key={i} className="bg-white rounded-lg border border-sky-200 p-3 mb-2">
                    <div className="font-medium text-navy mb-2">
                      Change at {o.change_at.join(" and ")}
                    </div>
                    {o.legs.map((leg, j) => (
                      <div key={j} className="flex items-center justify-between gap-2 mb-1">
                        <span>
                          {j + 1}. {leg.from} → {leg.to}
                          <span className="text-xs text-slate-500"> ({leg.lines.join(" / ")})</span>
                        </span>
                        <button type="button" onClick={() => searchLeg(leg.from, leg.to)}
                          className="text-xs rounded-md border border-navy text-navy font-semibold px-2 py-1 whitespace-nowrap">
                          Find trains
                        </button>
                      </div>
                    ))}
                {throughResults.filter((t) => t.change_station === o.change_at[0]).map((t, j) => (
                  <div key={`through-${j}`} className="mt-3 border-t border-sky-200 pt-3">
                    <div className="font-semibold text-navy">One through-ticket · change at {t.change_station}</div>
                    <div className="text-xs text-slate-600 mt-1">
                      #{t.leg1.number} ({t.leg1.line}) {t.leg1.departure}–{t.leg1.arrival}, then #{t.leg2.number} ({t.leg2.line}) {t.leg2.departure}–{t.leg2.arrival}; {t.transfer_min} min to change.
                    </div>
                    <div className="flex items-center justify-between gap-2 mt-2 text-xs">
                      <span>2nd Rs. {t.fare_second} · 1st Rs. {t.fare_first}</span>
                      <button type="button" onClick={() => chooseThrough(t)} className="rounded-md bg-navy text-white font-semibold px-3 py-1.5">Select one ticket</button>
                    </div>
                  </div>
                ))}
                  </div>
                ))}
              </>
            )}
          </div>
        )}
        {results?.map((r) => {
          const [typeLabel, typeStyle] = TYPE[r.service_type] || TYPE.slow;
          return (
            <button key={r.train_id} type="button" onClick={() => choose(r)}
              className={"w-full text-left bg-white rounded-xl border p-4 shadow-sm " + (selected?.train_id === r.train_id ? "border-amber ring-2 ring-amber" : "border-slate-200 hover:border-navy")}>
              <div className="flex justify-between items-center">
                <span className="text-lg font-bold text-navy">{r.departure} → {r.arrival}</span>
                <span className="flex gap-1 items-center">
                  <span className="text-xs rounded-full px-2 py-0.5 bg-navy/10 text-navy">{r.line}</span>
                  <span className={"text-xs rounded-full px-2 py-0.5 " + typeStyle}>{typeLabel}</span>
                </span>
              </div>
              <div className="text-xs text-slate-500 mt-1">
                {r.duration_min} min · #{r.number} ·{" "}
                {r.service_type === "ac"
                  ? `AC fare Rs. ${r.fare_first}`
                  : `2nd Rs. ${r.fare_second} · 1st Rs. ${r.fare_first}`}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
