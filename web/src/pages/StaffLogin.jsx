import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import Logo from "../components/Logo.jsx";
import { Card, Field, Button, Alert } from "../components/ui.jsx";

export default function StaffLogin() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(email.trim().toLowerCase(), password, true);
      navigate("/staff");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-10 px-4">
      <Card className="border-t-4 border-t-amber">
        <div className="flex items-center gap-3 mb-4">
          <Logo size={44} />
          <div>
            <h1 className="text-2xl font-bold text-navy leading-tight">Counter staff login</h1>
            <p className="text-sm text-slate-500">Authorised staff only. Accounts are issued by the administrator.</p>
          </div>
        </div>
        {error && <Alert>{error}</Alert>}
        <form onSubmit={onSubmit}>
          <Field label="Staff email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <Field label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          <Button type="submit" disabled={loading}>{loading ? "Logging in..." : "Login to counter"}</Button>
        </form>
        <p className="text-xs text-slate-500 mt-4 text-center">
          Forgot your password? Ask the administrator to reset it. Passenger? <Link to="/login" className="underline">Passenger login</Link>
        </p>
      </Card>
    </div>
  );
}
