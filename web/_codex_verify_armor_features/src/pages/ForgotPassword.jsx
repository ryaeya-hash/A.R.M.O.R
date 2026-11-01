import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { request } from "../api.js";
import { Card, Field, Button, Alert } from "../components/ui.jsx";
import PasswordFields, { passwordIsStrong } from "../components/PasswordFields.jsx";

export default function ForgotPassword() {
  const navigate = useNavigate();
  const [step, setStep] = useState("email");
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [password, setPassword] = useState("");
  const [info, setInfo] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const id = setTimeout(() => setCooldown(cooldown - 1), 1000);
    return () => clearTimeout(id);
  }, [cooldown]);

  async function sendCode(e) {
    e?.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await request("/auth/forgot-password", { method: "POST", body: { email: email.trim().toLowerCase() } });
      setInfo(res.message + (res.dev_mode ? " (Dev mode: the code is printed in the backend terminal.)" : ""));
      setStep("reset");
      setCooldown(60);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function onReset(e) {
    e.preventDefault();
    setError("");
    if (!/^\d{6}$/.test(otp)) return setError("Enter the 6-digit code.");
    if (!passwordIsStrong(password, email, "")) return setError("Please choose a stronger password (see the checklist).");
    setLoading(true);
    try {
      await request("/auth/reset-password", {
        method: "POST",
        body: { email: email.trim().toLowerCase(), otp, new_password: password },
      });
      navigate("/login", { state: { reset: true } });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-10 px-4 pb-10">
      <Card>
        <h1 className="text-2xl font-bold text-navy mb-1">Forgot your password?</h1>
        <p className="text-sm text-slate-500 mb-6">
          {step === "email" ? "Enter your Gmail and we will send you a 6-digit code." : "Enter the code and choose a new password."}
        </p>
        {info && step === "reset" && <Alert type="success">{info}</Alert>}
        {error && <Alert>{error}</Alert>}
        {step === "email" ? (
          <form onSubmit={sendCode}>
            <Field label="Gmail address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            <Button type="submit" disabled={loading}>{loading ? "Sending..." : "Send code"}</Button>
          </form>
        ) : (
          <form onSubmit={onReset}>
            <p className="text-sm text-slate-700 mb-3">Code sent to <b>{email}</b></p>
            <Field label="Verification code" inputMode="numeric" maxLength={6} placeholder="123456" value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
              style={{ letterSpacing: "0.4em", fontSize: "1.25rem", textAlign: "center" }} required />
            <PasswordFields label="New password" value={password} onChange={(e) => setPassword(e.target.value)} email={email} />
            <Button type="submit" disabled={loading}>{loading ? "Saving..." : "Change password"}</Button>
            <button type="button" onClick={sendCode} disabled={cooldown > 0}
              className="w-full mt-3 text-sm text-navy font-semibold disabled:text-slate-400">
              {cooldown > 0 ? `Send a new code in ${cooldown}s` : "Send a new code"}
            </button>
          </form>
        )}
        <p className="text-sm text-slate-500 mt-4 text-center"><Link to="/login" className="underline">Back to login</Link></p>
      </Card>
    </div>
  );
}
