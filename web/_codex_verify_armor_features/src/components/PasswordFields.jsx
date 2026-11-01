import { passwordChecks } from "../utils.js";
import { Field } from "./ui.jsx";

/** Password box with a live strength bar and checklist. */
export default function PasswordFields({ label = "Password", value, onChange, email = "", name = "" }) {
  const checks = passwordChecks(value, email, name);
  const passed = checks.filter((c) => c.ok).length;
  const strength =
    passed <= 2 ? ["Weak", "bg-red-500"] : passed <= 4 ? ["Fair", "bg-amber"] : passed === 5 ? ["Good", "bg-lime-500"] : ["Strong", "bg-green-600"];
  return (
    <>
      <Field label={label} type="password" value={value} onChange={onChange} autoComplete="new-password" required />
      {value && (
        <div className="-mt-2 mb-4">
          <div className="h-1.5 rounded bg-slate-200 overflow-hidden">
            <div className={"h-full " + strength[1]} style={{ width: `${(passed / checks.length) * 100}%` }} />
          </div>
          <p className="text-xs text-slate-600 mt-1">Strength: <b>{strength[0]}</b></p>
          <ul className="mt-1 text-xs space-y-0.5">
            {checks.map((c) => (
              <li key={c.label} className={c.ok ? "text-green-700" : "text-slate-500"}>{c.ok ? "✓" : "○"} {c.label}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

export const passwordIsStrong = (pw, email, name) => passwordChecks(pw, email, name).every((c) => c.ok);
