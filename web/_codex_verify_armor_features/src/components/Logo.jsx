export default function Logo({ size = 36 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-label="A.R.M.O.R logo">
      <path d="M24 3 6 10v13c0 11 7.5 19 18 22 10.5-3 18-11 18-22V10L24 3Z" fill="#0b2545" />
      <path d="M17 38 22 14M31 38 26 14" stroke="#f5a623" strokeWidth="2.5" strokeLinecap="round" />
      <path d="M19 32h10M20 26h8M21 20h6" stroke="#f5a623" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
