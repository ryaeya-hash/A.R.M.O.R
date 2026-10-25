import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { request } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Card, Field, Button, Alert } from "../components/ui.jsx";
import { GMAIL_RE, PHONE_RE } from "../utils.js";

export default function StaffRegisterPassenger() {
  const { token } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", phone: "", email: "" });
  const [photo, setPhoto] = useState(null);
  const [preview, setPreview] = useState(null);
  const [idChecked, setIdChecked] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const email = form.email.trim().toLowerCase();

  function onPhoto(e) {
    const f = e.target.files[0];
    setPhoto(f || null);
    setPreview(f ? URL.createObjectURL(f) : null);
  }

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    if (form.name.trim().length < 2) return setError("Enter the passenger's full name.");
    if (!PHONE_RE.test(form.phone)) return setError("Phone number must be 10 digits and start with 6, 7, 8 or 9.");
    if (email && !GMAIL_RE.test(email)) return setError("The email must be a valid Gmail address, or leave it empty.");
    if (!photo) return setError("A photo of the passenger is mandatory.");
    if (!idChecked) return setError("Please confirm that you checked the passenger's ID.");
    const data = new FormData();
    data.append("name", form.name.trim());
    data.append("phone", form.phone);
    data.append("email", email);
    data.append("photo", photo);
    setLoading(true);
    try {
      const p = await request("/staff/passengers", { method: "POST", token, form: data });
      navigate(`/staff/book/${p.id}`, { state: { justRegistered: true } });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-8 px-4 pb-10">
      <Card>
        <h1 className="text-2xl font-bold text-navy mb-1">Register a passenger</h1>
        <p className="text-sm text-slate-500 mb-6">
          For walk-in passengers. A photo is mandatory because it is used for face matching on trains.
        </p>
        {error && <Alert>{error}</Alert>}
        <form onSubmit={onSubmit} noValidate>
          <Field label="Full name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          <Field label="Phone number (10 digits)" inputMode="numeric" maxLength={10} value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value.replace(/\D/g, "") })} required />
          <Field label="Gmail address (optional)" type="email" placeholder="Leave empty if they have no email" value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <label className="block mb-3">
            <span className="block text-sm font-medium text-slate-700 mb-1">Passenger photo</span>
            <input type="file" accept="image/*" capture="user" onChange={onPhoto} className="block w-full text-sm" />
          </label>
          {preview && <img src={preview} alt="Preview" className="w-28 h-28 object-cover rounded-full border-2 border-amber mb-4" />}
          <label className="flex gap-2 items-start text-sm text-slate-700 mb-4">
            <input type="checkbox" checked={idChecked} onChange={(e) => setIdChecked(e.target.checked)} className="mt-1" />
            <span>I have checked the passenger's identity card and the details above match it.</span>
          </label>
          <Button type="submit" disabled={loading}>{loading ? "Registering..." : "Register and continue to booking"}</Button>
        </form>
        <p className="text-xs text-slate-500 mt-4 text-center">
          Already registered? <Link to="/staff" className="underline">Search for them</Link>
        </p>
      </Card>
    </div>
  );
}
