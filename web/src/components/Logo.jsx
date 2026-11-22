export default function Logo({ size = 28 }) {
  return (
    <span className="flex items-center gap-2.5">
      <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true">
        <rect x="2" y="2" width="24" height="24" rx="7" fill="#7C9CFF" />
        <path
          d="M9 15l3.5 3.5L19 10"
          stroke="#0E131D"
          strokeWidth="2.4"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span className="font-display text-lg font-bold">ActiveLabel</span>
    </span>
  );
}
