import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Card, Field, Button, Alert } from "../components/ui.jsx";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(email.trim().toLowerCase(), password);
      navigate("/book");
    } catch (err) {
      if (err.message === "EMAIL_NOT_VERIFIED") {
        navigate("/verify", { state: { email: email.trim().toLowerCase(), fromLogin: true } });
      } else {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-md mx-auto mt-10 px-4">
      <Card>
        <h1 className="text-2xl font-bold text-navy mb-1">Welcome back</h1>
        <p className="text-sm text-slate-500 mb-6">Log in to book and manage your tickets.</p>
        {location.state?.verified && <Alert type="success">Email verified. You can log in now.</Alert>}
        {location.state?.reset && <Alert type="success">Password changed. Log in with your new password.</Alert>}
        {error && <Alert>{error}</Alert>}
        <form onSubmit={onSubmit}>
          <Field label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <Field label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          <Button type="submit" disabled={loading}>{loading ? "Logging in..." : "Login"}</Button>
        </form>
        <p className="text-sm text-center mt-3">
          <Link to="/forgot-password" className="text-navy font-semibold underline">Forgot password?</Link>
        </p>
        <p className="text-sm text-slate-500 mt-4 text-center">
          New passenger? <Link to="/register" className="text-navy font-semibold underline">Create an account</Link>
        </p>
        <p className="text-xs text-slate-400 mt-2 text-center">
          Ticket counter staff? <Link to="/staff/login" className="underline">Staff login</Link>
        </p>
      </Card>
    </div>
  );
}
