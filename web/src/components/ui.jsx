export function Card({ children, className = "" }) {
  return <div className={"bg-white rounded-xl shadow-sm border border-slate-200 p-6 " + className}>{children}</div>;
}

export function Field({ label, ...props }) {
  return (
    <label className="block mb-4">
      <span className="block text-sm font-medium text-slate-700 mb-1">{label}</span>
      <input
        {...props}
        className="w-full rounded-md border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber"
      />
    </label>
  );
}

export function Select({ label, children, ...props }) {
  return (
    <label className="block mb-4">
      <span className="block text-sm font-medium text-slate-700 mb-1">{label}</span>
      <select
        {...props}
        className="w-full rounded-md border border-slate-300 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-amber"
      >
        {children}
      </select>
    </label>
  );
}

export function Button({ children, className = "", ...props }) {
  return (
    <button
      {...props}
      className={
        "w-full rounded-md bg-navy text-white font-semibold py-2.5 hover:bg-navy-light disabled:opacity-50 disabled:cursor-not-allowed " +
        className
      }
    >
      {children}
    </button>
  );
}

export function Alert({ type = "error", children }) {
  const styles =
    type === "error"
      ? "bg-red-50 text-red-700 border-red-200"
      : "bg-green-50 text-green-700 border-green-200";
  return <div className={"rounded-md border px-3 py-2 text-sm mb-4 " + styles}>{children}</div>;
}
