import { createContext, useContext, useState } from "react";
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
    localStorage.setItem("armor_user", JSON.stringify(u));
    setUser(u);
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
