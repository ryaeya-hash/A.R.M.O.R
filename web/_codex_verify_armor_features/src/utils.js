export const GMAIL_RE = /^(?!.*\.\.)[a-z0-9][a-z0-9.]{4,28}[a-z0-9]@gmail\.com$/;
export const PHONE_RE = /^[6-9]\d{9}$/;

export function passwordChecks(pw, email = "", name = "") {
  const local = email.split("@")[0].toLowerCase();
  const low = pw.toLowerCase();
  const nameParts = name.toLowerCase().split(/\s+/).filter((p) => p.length >= 4);
  return [
    { ok: pw.length >= 8, label: "At least 8 characters" },
    { ok: /[A-Z]/.test(pw), label: "An uppercase letter" },
    { ok: /[a-z]/.test(pw), label: "A lowercase letter" },
    { ok: /\d/.test(pw), label: "A number" },
    { ok: /[^A-Za-z0-9]/.test(pw), label: "A special character (@ # $ !)" },
    {
      ok: !(local.length >= 4 && low.includes(local)) && !nameParts.some((p) => low.includes(p)),
      label: "Does not contain your name or email",
    },
  ];
}

export function localISO(d = new Date()) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function nowHHMM() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export const fmtTime = (iso) =>
  new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export const fmtDateTime = (iso) =>
  new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function ticketState(t, now = Date.now()) {
  if (!t.valid_until) return "expired";
  if (now > new Date(t.valid_until).getTime()) return "expired";
  if (t.valid_from && now < new Date(t.valid_from).getTime()) return "upcoming";
  return "active";
}

// Times from the server for challans, notifications etc. are UTC without a "Z", so add it.
export const fmtUtc = (s) => (s ? fmtDateTime(s + "Z") : "");
export const dateUtc = (s) =>
  s ? new Date(s + "Z").toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "";
export const inr = (n) => `Rs. ${Number(n).toFixed(0)}`;

export const CHALLAN_BADGE = {
  unpaid: ["Unpaid", "bg-amber/25 text-amber-dark"],
  disputed: ["Under review", "bg-sky-100 text-sky-700"],
  paid: ["Paid", "bg-green-100 text-green-700"],
  waived: ["Cancelled", "bg-slate-100 text-slate-600"],
};
