import { useEffect, useState } from "react";
import { request } from "../api.js";
import { Select, Button, Alert } from "./ui.jsx";
import { localISO, nowHHMM } from "../utils.js";

/** Pick a line, stations, date and a train. Calls onPick({service, line, from, to, date}) or onPick(null). */
export default function TrainSearch({ onPick }) {
  const [lines, setLines] = useState({});
  const [line, setLine] = useState("Central");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [date, setDate] = useState(localISO());
  const [after, setAfter] = useState(nowHHMM());
  const [results, setResults] = useState(null);
  const [selected, setSelected] = useState(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");

  const tomorrow = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return localISO(d); })();

  function pickLine(name, all = lines) {
    const st = all[name] || [];
    const f = st.includes("Thane") ? "Thane" : st[0];
    setLine(name);
    setFrom(f);
    setTo(f === st[0] ? st[st.length - 1] : st[0]);
    setResults(null);
    setSelected(null);
    onPick(null);
  }

  useEffect(() => {
    request("/local/lines")
      .then((data) => { setLines(data); pickLine("Central", data); })
      .catch((e) => setError(e.message));
  }, []);

  async function onSearch(e) {
    e.preventDefault();
    setError("");
    if (from === to) return setError("Choose two different stations.");
    setSearching(true);
    setSelected(null);
    onPick(null);
    try {
      const p = new URLSearchParams({ line, from_station: from, to_station: to, journey_date: date, after });
      setResults(await request("/local/search?" + p.toString()));
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  function choose(r) {
    setSelected(r);
    onPick({ service: r, line, from, to, date });
  }

  const stations = lines[line] || [];
  return (
    <div>
      <h2 className="text-2xl font-bold text-navy mb-1">Find a local train</h2>
      <p className="text-xs text-amber-dark mb-4">Sample timetable for the prototype, not the official Mumbai local schedule.</p>
      <div className="flex gap-2 mb-4 flex-wrap">
        {Object.keys(lines).map((n) => (
          <button key={n} type="button" onClick={() => pickLine(n)}
            className={"px-3 py-1.5 rounded-full text-sm font-medium border " + (line === n ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300")}>
            {n}
          </button>
        ))}
      </div>
      {error && <Alert>{error}</Alert>}
      <form onSubmit={onSearch}>
        <div className="grid grid-cols-2 gap-3">
          <Select label="From" value={from} onChange={(e) => { setFrom(e.target.value); setResults(null); onPick(null); }}>
            {stations.map((s) => <option key={s}>{s}</option>)}
          </Select>
          <Select label="To" value={to} onChange={(e) => { setTo(e.target.value); setResults(null); onPick(null); }}>
            {stations.map((s) => <option key={s}>{s}</option>)}
          </Select>
        </div>
        <button type="button" onClick={() => { setFrom(to); setTo(from); setResults(null); onPick(null); }}
          className="text-sm text-navy underline mb-3">Swap stations</button>
        <div className="grid grid-cols-2 gap-3">
          <Select label="Date" value={date} onChange={(e) => { setDate(e.target.value); setAfter(e.target.value === localISO() ? nowHHMM() : "00:00"); setResults(null); onPick(null); }}>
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

      <div className="space-y-3 mt-5">
        {results && results.length === 0 && <p className="text-slate-500 text-sm">No trains found after this time. Try an earlier time or tomorrow.</p>}
        {results?.map((r) => (
          <button key={r.train_id} type="button" onClick={() => choose(r)}
            className={"w-full text-left bg-white rounded-xl border p-4 shadow-sm " + (selected?.train_id === r.train_id ? "border-amber ring-2 ring-amber" : "border-slate-200 hover:border-navy")}>
            <div className="flex justify-between items-center">
              <span className="text-lg font-bold text-navy">{r.departure} → {r.arrival}</span>
              <span className={"text-xs rounded-full px-2 py-0.5 " + (r.service_type === "fast" ? "bg-amber/30 text-amber-dark" : "bg-slate-100 text-slate-600")}>
                {r.service_type === "fast" ? "Fast" : "Slow"}
              </span>
            </div>
            <div className="text-xs text-slate-500 mt-1">{r.duration_min} min · #{r.number} · 2nd Rs. {r.fare_second} · 1st Rs. {r.fare_first}</div>
          </button>
        ))}
      </div>
    </div>
  );
}
