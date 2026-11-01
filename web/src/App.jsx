import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Navbar from "./components/Navbar.jsx";
import Tracker from "./components/Tracker.jsx";
import Login from "./pages/Login.jsx";
import Register from "./pages/Register.jsx";
import Verify from "./pages/Verify.jsx";
import ForgotPassword from "./pages/ForgotPassword.jsx";
import Book from "./pages/Book.jsx";
import MyTickets from "./pages/MyTickets.jsx";
import LiveTrip from "./pages/LiveTrip.jsx";
import Profile from "./pages/Profile.jsx";
import StaffLogin from "./pages/StaffLogin.jsx";
import StaffDashboard from "./pages/StaffDashboard.jsx";
import StaffRegisterPassenger from "./pages/StaffRegisterPassenger.jsx";
import StaffBook from "./pages/StaffBook.jsx";
import StaffHistory from "./pages/StaffHistory.jsx";
import Challans from "./pages/Challans.jsx";
import ChallanDetail from "./pages/ChallanDetail.jsx";
import Notifications from "./pages/Notifications.jsx";
import ReviewLogin from "./pages/ReviewLogin.jsx";
import ReviewDashboard from "./pages/ReviewDashboard.jsx";
import Passes from "./pages/Passes.jsx";
import StaffPasses from "./pages/StaffPasses.jsx";
import CctvCameras from "./pages/CctvCameras.jsx";
import TcCctvFollowups from "./pages/TcCctvFollowups.jsx";

function RoleRoute({ role, children }) {
  const { token, user } = useAuth();
  const roles = Array.isArray(role) ? role : [role];
  if (!token) return <Navigate to={roles[0] === "staff" ? "/staff/login" : roles[0] === "admin" || roles[0] === "tc" ? "/review/login" : "/login"} replace />;
  if (!roles.includes(user?.role)) return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  const { token, user } = useAuth();
  const home = !token ? "/login" : user?.role === "staff" ? "/staff" : user?.role === "admin" || user?.role === "tc" ? "/review" : "/book";
  return (
    <>
      <Navbar />
      <Tracker />
      <Routes>
        <Route path="/" element={<Navigate to={home} replace />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/verify" element={<Verify />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/book" element={<RoleRoute role="passenger"><Book /></RoleRoute>} />
        <Route path="/passes" element={<RoleRoute role="passenger"><Passes /></RoleRoute>} />
        <Route path="/tickets" element={<RoleRoute role="passenger"><MyTickets /></RoleRoute>} />
        <Route path="/tickets/:id/map" element={<RoleRoute role="passenger"><LiveTrip /></RoleRoute>} />
        <Route path="/profile" element={<RoleRoute role="passenger"><Profile /></RoleRoute>} />
        <Route path="/challans" element={<RoleRoute role="passenger"><Challans /></RoleRoute>} />
        <Route path="/challans/:id" element={<RoleRoute role="passenger"><ChallanDetail /></RoleRoute>} />
        <Route path="/notifications" element={<RoleRoute role={["passenger", "admin", "tc"]}><Notifications /></RoleRoute>} />
        <Route path="/review/login" element={<ReviewLogin />} />
        <Route path="/review" element={<RoleRoute role={["admin", "tc"]}><ReviewDashboard /></RoleRoute>} />
        <Route path="/review/cctv-cameras" element={<RoleRoute role="admin"><CctvCameras /></RoleRoute>} />
        <Route path="/review/tc-cctv-followups" element={<RoleRoute role="tc"><TcCctvFollowups /></RoleRoute>} />
        <Route path="/staff/login" element={<StaffLogin />} />
        <Route path="/staff" element={<RoleRoute role="staff"><StaffDashboard /></RoleRoute>} />
        <Route path="/staff/register" element={<RoleRoute role="staff"><StaffRegisterPassenger /></RoleRoute>} />
        <Route path="/staff/book/:id" element={<RoleRoute role="staff"><StaffBook /></RoleRoute>} />
        <Route path="/staff/history" element={<RoleRoute role="staff"><StaffHistory /></RoleRoute>} />
        <Route path="/staff/passes" element={<RoleRoute role="staff"><StaffPasses /></RoleRoute>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
