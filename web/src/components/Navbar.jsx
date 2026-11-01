import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import Logo from "./Logo.jsx";
import NotificationBell from "./NotificationBell.jsx";

const SUBTITLE = { staff: "Ticket Counter", admin: "Review Desk", tc: "Review Desk" };

export default function Navbar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const role = user?.role;

  const linkClass = ({ isActive }) =>
    "px-3 py-2 rounded-md text-sm font-medium " +
    (isActive ? "bg-navy-light text-amber" : "text-slate-200 hover:text-white");

  function doLogout() {
    logout();
    navigate(role === "staff" ? "/staff/login" : role === "admin" || role === "tc" ? "/review/login" : "/login");
  }

  return (
    <header className="bg-navy shadow">
      <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between flex-wrap gap-2">
        <Link to="/" className="flex items-center gap-2">
          <Logo />
          <div className="leading-tight">
            <div className="text-white font-bold tracking-widest">A.R.M.O.R</div>
            <div className="text-[10px] text-amber uppercase tracking-wider">{SUBTITLE[role] || "Railway Monitoring"}</div>
          </div>
        </Link>
        {user ? (
          <nav className="flex items-center gap-1 flex-wrap">
            {role === "staff" && (
              <>
                <NavLink to="/staff" end className={linkClass}>Dashboard</NavLink>
                <NavLink to="/staff/register" className={linkClass}>Register passenger</NavLink>
                <NavLink to="/staff/history" className={linkClass}>Bookings and log</NavLink>
                <NavLink to="/staff/passes" className={linkClass}>Pass desk</NavLink>
              </>
            )}
            {(role === "admin" || role === "tc") && (
              <>
                <NavLink to="/review" className={linkClass}>Disputes</NavLink>
                <NotificationBell />
              </>
            )}
            {role === "tc" && <NavLink to="/review/tc-cctv-followups" className={linkClass}>Incident follow-ups</NavLink>}
            {role === "admin" && (
              <NavLink to="/review/cctv-cameras" className={linkClass}>Cameras</NavLink>
            )}
            {role === "passenger" && (
              <>
                <NavLink to="/book" className={linkClass}>Book Ticket</NavLink>
                <NavLink to="/passes" className={linkClass}>Rail Passes</NavLink>
                <NavLink to="/tickets" className={linkClass}>My Tickets</NavLink>
                <NavLink to="/challans" className={linkClass}>Challans</NavLink>
                <NavLink to="/profile" className={linkClass}>Profile</NavLink>
                <NotificationBell />
              </>
            )}
            <span className="hidden sm:inline text-xs text-slate-300 ml-3">
              {role === "passenger" ? user.passenger_code : `${user.name} (${role})`}
            </span>
            <button onClick={doLogout}
              className="ml-3 px-3 py-1.5 rounded-md bg-amber text-navy text-sm font-semibold hover:bg-amber-dark">
              Logout
            </button>
          </nav>
        ) : (
          <nav className="flex items-center gap-1">
            <NavLink to="/login" className={linkClass}>Login</NavLink>
            <NavLink to="/register" className={linkClass}>Register</NavLink>
            <NavLink to="/staff/login" className={linkClass}>Staff</NavLink>
            <NavLink to="/review/login" className={linkClass}>Admin / TC</NavLink>
          </nav>
        )}
      </div>
    </header>
  );
}
