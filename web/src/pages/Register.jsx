import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Card, Field, Button, Alert } from "../components/ui.jsx";
import { GMAIL_RE, PHONE_RE, passwordChecks } from "../utils.js";

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", phone: "", password: "" });
  const [photo, setPhoto] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const email = form.email.trim().toLowerCase();
  const emailOk = GMAIL_RE.test(email);
  const phoneOk = PHONE_RE.test(form.phone);
  const checks = passwordChecks(form.password, email, form.name);
  const passed = checks.filter((c) => c.ok).length;
  const strength = passed <= 2 ? ["Weak", "bg-red-500"] : passed <= 4 ? ["Fair", "bg-amber"] : passed === 5 ? ["Good", "bg-lime-500"] : ["Strong", "bg-green-600"];

  function onPhoto(e) {
    const file = e.target.files[0];
    setPhoto(file || null);
    setPreview(file ? URL.createObjectURL(file) : null);
  }

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    if (form.name.trim().length < 2) return setError("Please enter your full name.");
    if (!emailOk) return setError("Enter a valid Gmail address (for example name@gmail.com).");
    if (!phoneOk) return setError("Phone number must be exactly 10 digits and start with 6, 7, 8 or 9.");
    if (checks.some((c) => !c.ok)) return setError("Please choose a stronger password (see the checklist).");
    if (!photo) return setError("Please upload a recent photo of yourself.");

    const data = new FormData();
    data.append("name", form.name.trim());
    data.append("email", email);
    data.append("phone", form.phone);
    data.append("password", form.password);
    data.append("photo", photo);

    setLoading(true);
    try {
      const res = await register(data);
      navigate("/verify", { state: { email, emailSent: res.email_sent } });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-10 px-4 pb-10">
      <Card>
        <h1 className="text-2xl font-bold text-navy mb-1">Create your account</h1>
        <p className="text-sm text-slate-500 mb-6">
          You will get a permanent Passenger ID. We will email a 6-digit code to verify your Gmail.
        </p>
        {error && <Alert>{error}</Alert>}
        <form onSubmit={onSubmit} noValidate>
          <Field label="Full name" value={form.name} onChange={set("name")} required />
          <Field label="Gmail address" type="email" placeholder="name@gmail.com" value={form.email} onChange={set("email")} required />
          {form.email && !emailOk && <p className="text-xs text-red-600 -mt-3 mb-3">Enter a valid @gmail.com address.</p>}
          <Field
            label="Phone number (10 digits)"
            type="tel"
            inputMode="numeric"
            maxLength={10}
            value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value.replace(/\D/g, "") })}
            required
          />
          {form.phone && !phoneOk && (
            <p className="text-xs text-red-600 -mt-3 mb-3">Must be 10 digits, starting with 6, 7, 8 or 9.</p>
          )}
          <Field label="Password" type="password" value={form.password} onChange={set("password")} required />
          {form.password && (
            <div className="-mt-2 mb-4">
              <div className="h-1.5 rounded bg-slate-200 overflow-hidden">
                <div className={"h-full " + strength[1]} style={{ width: `${(passed / checks.length) * 100}%` }} />
              </div>
              <p className="text-xs text-slate-600 mt-1">Strength: <b>{strength[0]}</b></p>
              <ul className="mt-1 text-xs space-y-0.5">
                {checks.map((c) => (
                  <li key={c.label} className={c.ok ? "text-green-700" : "text-slate-500"}>
                    {c.ok ? "✓" : "○"} {c.label}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <label className="block mb-4">
            <span className="block text-sm font-medium text-slate-700 mb-1">Reference photo (JPG or PNG)</span>
            <input type="file" accept="image/jpeg,image/png" onChange={onPhoto} className="block w-full text-sm" />
          </label>
          {preview && <img src={preview} alt="Preview" className="w-24 h-24 object-cover rounded-full border-2 border-amber mb-4" />}
          <Button type="submit" disabled={loading}>{loading ? "Sending code..." : "Register and send code"}</Button>
        </form>
        <p className="text-sm text-slate-500 mt-4 text-center">
          Already registered? <Link to="/login" className="text-navy font-semibold underline">Login</Link>
        </p>
      </Card>
    </div>
  );
}
