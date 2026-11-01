import { useEffect, useState } from "react";
import { fetchBlob, request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Alert, Card } from "../components/ui.jsx";

function CameraFeed({ camera, token }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let objectUrl = "";
    fetchBlob(`/review/cctv-cameras/${camera.id}/video`, token)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        if (active) setUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch((e) => { if (active) setError(e.message); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [camera.id, token]);

  return <Card className="overflow-hidden p-0">
    <div className="px-4 py-3 flex justify-between items-start gap-3">
      <div><h3 className="font-bold text-navy">{camera.coach} · {camera.type}</h3>
        <p className="text-xs text-slate-500">{camera.position}</p></div>
      <span className="rounded-full bg-green-100 text-green-800 px-2 py-1 text-xs">LOOPING</span>
    </div>
    {error ? <div className="bg-slate-900 text-white p-6 text-sm">Could not load this feed: {error}</div>
      : url ? <video className="block w-full aspect-video bg-black object-contain" src={url}
          autoPlay muted loop playsInline controls preload="auto" />
        : <div className="aspect-video bg-slate-900 text-white flex items-center justify-center text-sm">Loading camera feed…</div>}
  </Card>;
}

export default function CctvCameras() {
  const { token } = useAuth();
  const [catalog, setCatalog] = useState(null);
  const [section, setSection] = useState("Harbour");
  const [station, setStation] = useState("Vashi");
  const [trains, setTrains] = useState(null);
  const [trainId, setTrainId] = useState("");
  const [cameras, setCameras] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    request("/review/cctv-catalog", { token }).then(setCatalog).catch((e) => setError(e.message));
    request("/review/cctv-cameras", { token }).then(setCameras).catch((e) => setError(e.message));
  }, [token]);

  const currentSection = catalog?.find((item) => item.name === section);
  const stations = currentSection?.stations || [];
  const activeStation = stations.includes(station) ? station : (stations[0] || "");

  useEffect(() => {
    if (!activeStation) return;
    let active = true;
    setTrains(null);
    setTrainId("");
    const query = new URLSearchParams({ line: section, station: activeStation });
    request(`/review/cctv-catalog/trains?${query}`, { token })
      .then((rows) => {
        if (!active) return;
        setTrains(rows);
        const first = rows.find((train) => train.number === "HSD0800") || rows[0];
        setTrainId(first ? String(first.id) : "");
      })
      .catch((e) => { if (active) { setError(e.message); setTrains([]); } });
    return () => { active = false; };
  }, [section, activeStation, token]);

  const selectedTrain = trains?.find((train) => String(train.id) === trainId);
  const hasDemoFeeds = section === "Harbour" && activeStation === "Vashi" && selectedTrain?.number === "HSD0800";
  const orderedCameras = hasDemoFeeds ? cameras : [];

  return <main className="max-w-6xl mx-auto mt-8 px-4 pb-10">
    <div className="mb-5">
      <h1 className="text-2xl font-bold text-navy">Cameras</h1>
      <p className="text-sm text-slate-600 mt-1">Admin-only saved camera demos. Feeds play muted on repeat; they are not live connections.</p>
    </div>
    {error && <Alert>{error}</Alert>}

    <Card className="mb-4">
      <h2 className="text-xs uppercase tracking-wide text-slate-500 font-bold mb-2">1 · Railway section</h2>
      <div className="flex gap-2 flex-wrap">
        {catalog?.map((item) => <button key={item.name}
          onClick={() => { setSection(item.name); setStation(item.name === "Harbour" ? "Vashi" : item.stations[0] || ""); }}
          className={`px-4 py-2 rounded-full text-sm font-semibold border ${section === item.name ? "bg-navy text-white border-navy" : "bg-white text-navy border-slate-300"}`}>
          {item.name}
        </button>)}
      </div>
    </Card>

    <Card className="mb-4">
      <h2 className="text-xs uppercase tracking-wide text-slate-500 font-bold mb-2">2 · Station</h2>
      <div className="flex gap-2 flex-wrap">
        {stations.map((name) => <button key={name} onClick={() => setStation(name)}
          className={`px-3 py-1.5 rounded-full text-sm border ${activeStation === name ? "bg-amber text-navy border-amber" : "bg-white text-slate-700 border-slate-300"}`}>
          {name}
        </button>)}
      </div>
      {section === "Harbour" && <p className="mt-3 text-xs text-slate-500">This camera browser includes the Navi Mumbai corridor stations you listed under Harbour.</p>}
    </Card>

    <Card className="mb-5">
      <label htmlFor="camera-train" className="block text-xs uppercase tracking-wide text-slate-500 font-bold mb-2">3 · Local train</label>
      {trains === null ? <p className="text-sm text-slate-500">Loading trains stopping at {activeStation || "this station"}…</p>
        : trains.length ? <select id="camera-train" value={trainId} onChange={(e) => setTrainId(e.target.value)}
            className="w-full max-w-2xl rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
            {trains.map((train) => <option key={train.id} value={train.id}>
              {train.number} · {train.name} · {train.station_time} at {activeStation}
            </option>)}
          </select>
          : <p className="text-sm text-slate-500">No local trains are in the sample timetable for this station yet.</p>}
      {selectedTrain && <p className="mt-2 text-xs text-slate-500">{selectedTrain.line} · {selectedTrain.service_type} · {selectedTrain.direction}</p>}
    </Card>

    <div className="flex items-center justify-between gap-3 mb-3">
      <h2 className="text-lg font-bold text-navy">4 · Coaches and cameras</h2>
      {hasDemoFeeds && <span className="text-xs text-slate-500">{orderedCameras.length} demo feeds</span>}
    </div>
    {hasDemoFeeds
      ? <div className="grid md:grid-cols-2 gap-4">{orderedCameras.map((camera) => <CameraFeed key={camera.id} camera={camera} token={token} />)}</div>
      : <Card><p className="text-sm text-slate-600">No demo camera clips are attached to this train yet. The supplied Vashi videos are attached to sample train HSD0800. Other trains and sections can be added later.</p></Card>}
  </main>;
}
