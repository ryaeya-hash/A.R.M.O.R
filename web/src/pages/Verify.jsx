import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { request } from "../api.js";
import { Card, Field, Button, Alert } from "../components/ui.jsx";

export default function Verify() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state || {};
  const [email, setEmail] = useState(state.email || "");
  const [otp, setOtp] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState(
    state.emailSent === false
      ? "Email sending is not set up yet (dev mode). Look in the backend terminal for your code."
      : state.email ? "We sent a 6-digit code to your Gmail." : ""
  );
  const [loading, setLoading] = useState(false);
  const [cooldown, setCooldown] = useState(state.fromLogin ? 0 : 60);

  useEffect(() => {
    if (cooldown <= 0) return;
    const id = setTimeout(() => setCooldown(cooldown - 1), 1000);
    return () => clearTimeout(id);
  }, [cooldown]);

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    if (!/^\d{6}$/.test(otp)) return setError("Enter the 6-digit code.");
    setLoading(true);
    try {
      await request("/auth/verify-otp", { method: "POST", body: { email: email.trim().toLowerCase(), otp } });
      navigate("/login", { state: { verified: true } });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function onResend() {
    setError("");
    try {
      const res = await request("/auth/resend-otp", { method: "POST", body: { email: email.trim().toLowerCase() } });
      setInfo(res.email_sent === false
        ? "Dev mode: look in the backend terminal for the new code."
        : "A new code was sent to your Gmail.");
      setCooldown(60);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-10 px-4">
      <Card>
        <h1 className="text-2xl font-bold text-navy mb-1">Verify your email</h1>
        <p className="text-sm text-slate-500 mb-6">Enter the 6-digit code. It is valid for 10 minutes.</p>
        {info && <Alert type="success">{info}</Alert>}
        {error && <Alert>{error}</Alert>}
        <form onSubmit={onSubmit}>
          {!state.email && (
            <Field label="Gmail address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          )}
          {state.email && <p className="text-sm text-slate-700 mb-3">Code sent to <b>{email}</b></p>}
          <Field
            label="Verification code"
            inputMode="numeric"
            maxLength={6}
            placeholder="123456"
            value={otp}
            onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
            style={{ letterSpacing: "0.4em", fontSize: "1.25rem", textAlign: "center" }}
            required
          />
          <Button type="submit" disabled={loading}>{loading ? "Verifying..." : "Verify"}</Button>
        </form>
        <button
          onClick={onResend}
          disabled={cooldown > 0 || !email}
          className="w-full mt-3 text-sm text-navy font-semibold disabled:text-slate-400"
        >
          {cooldown > 0 ? `Send a new code in ${cooldown}s` : "Send a new code"}
        </button>
        <p className="text-sm text-slate-500 mt-3 text-center">
          <Link to="/login" className="underline">Back to login</Link>
        </p>
      </Card>
    </div>
  );
}
