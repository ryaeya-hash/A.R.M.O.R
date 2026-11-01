import { useEffect, useState } from "react";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import AuthImage from "../components/AuthImage.jsx";
import CameraCapture from "../components/CameraCapture.jsx";
import PasswordFields, { passwordIsStrong } from "../components/PasswordFields.jsx";
import { Card, Field, Button, Alert } from "../components/ui.jsx";
import { PHONE_RE } from "../utils.js";

export default function Profile() {
  const { token, user, updateUser } = useAuth();
  const [p, setP] = useState(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [photoVersion, setPhotoVersion] = useState(0);
  const [showCam, setShowCam] = useState(false);
  const [msg, setMsg] = useState({ detail: "", photo: "", pw: "" });
  const [err, setErr] = useState({ detail: "", photo: "", pw: "" });
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    let active = true;
    setP(null);
    setName("");
    setPhone("");
    setErr((x) => ({ ...x, detail: "" }));
    request("/profile", { token }).then((d) => {
      if (!active) return;
      setP(d); setName(d.name); setPhone(d.phone);
    }).catch((e) => {
      if (active) setErr((x) => ({ ...x, detail: e.message }));
    });
    return () => { active = false; };
  }, [token]);

  const flash = (key, ok, text) => {
    setMsg((m) => ({ ...m, [key]: ok ? text : "" }));
    setErr((e) => ({ ...e, [key]: ok ? "" : text }));
  };

  async function saveDetails(e) {
    e.preventDefault();
    if (name.trim().length < 2) return flash("detail", false, "Please enter your full name.");
    if (!PHONE_RE.test(phone)) return flash("detail", false, "Phone number must be 10 digits and start with 6, 7, 8 or 9.");
    setBusy("detail");
    try {
      const d = await request("/profile", { method: "PATCH", token, body: { name: name.trim(), phone } });
      if (localStorage.getItem("armor_token") !== token) return;
      setP(d);
      updateUser({ ...user, name: d.name, phone: d.phone });
      flash("detail", true, "Details saved.");
    } catch (ex) { flash("detail", false, ex.message); } finally { setBusy(""); }
  }

  // called when the camera has taken a good photo (file is null while retaking)
  async function uploadPhoto(file) {
    if (!file) return;
    const form = new FormData();
    form.append("photo", file);
    setBusy("photo");
    try {
      await request("/profile/photo", { method: "POST", token, form });
      setPhotoVersion((v) => v + 1);
      setShowCam(false);
      flash("photo", true, "Photo updated.");
    } catch (ex) { flash("photo", false, ex.message); } finally { setBusy(""); }
  }

  async function changePassword(e) {
    e.preventDefault();
    if (!passwordIsStrong(next, p?.email || "", p?.name || "")) return flash("pw", false, "Please choose a stronger password (see the checklist).");
    setBusy("pw");
    try {
      await request("/profile/change-password", { method: "POST", token, body: { current_password: cur, new_password: next } });
      setCur(""); setNext("");
      flash("pw", true, "Password changed.");
    } catch (ex) { flash("pw", false, ex.message); } finally { setBusy(""); }
  }

  if (!p) return <div className="max-w-2xl mx-auto mt-10 px-4">{err.detail ? <Alert>{err.detail}</Alert> : <p className="text-slate-500">Loading...</p>}</div>;

  return (
    <div className="max-w-2xl mx-auto mt-8 px-4 pb-10 space-y-6">
      <Card>
        <div className="flex items-center gap-5">
          <AuthImage path="/profile/photo" version={photoVersion} className="w-24 h-24 rounded-full object-cover border-4 border-amber" alt="Your photo" />
          <div className="flex-1">
            <h1 className="text-2xl font-bold text-navy">{p.name}</h1>
            <div className="text-sm text-slate-600">Passenger ID: <b>{p.passenger_code}</b></div>
            <div className="text-xs text-slate-500">Member since {new Date(p.created_at + "Z").toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })}</div>
            {!showCam && (
              <button type="button" onClick={() => { setShowCam(true); setMsg((m) => ({ ...m, photo: "" })); setErr((x) => ({ ...x, photo: "" })); }}
                className="inline-block mt-2 text-sm text-navy font-semibold underline">
                Change photo (use camera)
              </button>
            )}
            {msg.photo && <p className="text-xs text-green-700">{msg.photo}</p>}
            {err.photo && <p className="text-xs text-red-600">{err.photo}</p>}
          </div>
        </div>
        {showCam && (
          <div className="mt-5 border-t border-slate-200 pt-4">
            {busy === "photo" && <p className="text-sm text-slate-500 mb-2">Uploading...</p>}
            <CameraCapture onCapture={uploadPhoto} />
            <button type="button" onClick={() => setShowCam(false)} className="text-sm text-slate-500 underline">Cancel</button>
          </div>
        )}
      </Card>

      <Card>
        <h2 className="text-lg font-bold text-navy mb-4">Your details</h2>
        {msg.detail && <Alert type="success">{msg.detail}</Alert>}
        {err.detail && <Alert>{err.detail}</Alert>}
        <form onSubmit={saveDetails}>
          <Field label="Full name" value={name} onChange={(e) => setName(e.target.value)} required />
          <Field label="Phone number (10 digits)" inputMode="numeric" maxLength={10} value={phone}
            onChange={(e) => setPhone(e.target.value.replace(/\D/g, ""))} required />
          <label className="block mb-4">
            <span className="block text-sm font-medium text-slate-700 mb-1">Gmail address</span>
            <input value={p.email || "No email on file (registered at a counter)"} disabled
              className="w-full rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-slate-500" />
            <span className="text-xs text-slate-400">Your email cannot be changed because it is your login.</span>
          </label>
          <Button type="submit" disabled={busy === "detail"}>{busy === "detail" ? "Saving..." : "Save details"}</Button>
        </form>
      </Card>

      {p.email && (
        <Card>
          <h2 className="text-lg font-bold text-navy mb-4">Change password</h2>
          {msg.pw && <Alert type="success">{msg.pw}</Alert>}
          {err.pw && <Alert>{err.pw}</Alert>}
          <form onSubmit={changePassword}>
            <Field label="Current password" type="password" value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" required />
            <PasswordFields label="New password" value={next} onChange={(e) => setNext(e.target.value)} email={p.email} name={p.name} />
            <Button type="submit" disabled={busy === "pw"}>{busy === "pw" ? "Saving..." : "Change password"}</Button>
          </form>
        </Card>
      )}
    </div>
  );
}
