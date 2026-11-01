import { createContext, useContext, useEffect, useState } from "react";
import { request } from "./api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem("armor_token"));
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("armor_user"));
    } catch {
      return null;
    }
  });

  // Keep another open tab in sync when the browser account is switched there.
  useEffect(() => {
    function syncSession(event) {
      if (event.key !== "armor_token" && event.key !== "armor_user") return;
      setToken(localStorage.getItem("armor_token"));
      try { setUser(JSON.parse(localStorage.getItem("armor_user"))); }
      catch { setUser(null); }
    }
    window.addEventListener("storage", syncSession);
    return () => window.removeEventListener("storage", syncSession);
  }, []);

  // kind: "passenger" (default), "staff" / true, or "review" (admin and TC)
  async function login(email, password, kind = "passenger") {
    const form = new URLSearchParams();
    form.append("username", email);
    form.append("password", password);
    const data = await request(kind === "review" ? "/review/login" : kind === true || kind === "staff" ? "/staff/login" : "/auth/login", { method: "POST", form });
    localStorage.setItem("armor_token", data.access_token);
    localStorage.setItem("armor_user", JSON.stringify(data.user));
    setToken(data.access_token);
    setUser(data.user);
  }

  async function register(formData) {
    return request("/auth/register", { method: "POST", form: formData });
  }

  function updateUser(u) {
    // A save request from a page belonging to a previous account can finish
    // after logout or account switching. Do not let that stale response write
    // over the currently signed-in account.
    let storedUser = null;
    try { storedUser = JSON.parse(localStorage.getItem("armor_user")); } catch {}
    if (!localStorage.getItem("armor_token") || storedUser?.id !== u?.id) return;
    localStorage.setItem("armor_user", JSON.stringify(u));
    setUser((current) => current?.id === u?.id ? u : current);
  }

  function logout() {
    localStorage.removeItem("armor_token");
    localStorage.removeItem("armor_user");
    setToken(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ token, user, login, register, logout, updateUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
