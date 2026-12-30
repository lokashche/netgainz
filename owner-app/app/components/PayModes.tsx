import { PAYMENT_MODES } from "@/lib/orders";

/** How the money came or went, one tap. */
export default function PayModes({
  mode,
  onChange,
}: {
  mode: string | null;
  onChange: (mode: string) => void;
}) {
  return (
    <div>
      <span className="ng-label">Payment mode</span>
      <div className="grid grid-cols-4 gap-2" role="group" aria-label="Payment mode">
        {PAYMENT_MODES.map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => onChange(m)}
            aria-pressed={mode === m}
            className={`px-1 min-h-[48px] rounded-xl text-sm leading-tight border transition-colors ${
              mode === m
                ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
                : "border-[#4A5851] text-[#C9D5CF] hover:text-[#E6EDEA]"
            }`}
          >
            {m === "Bank Transfer" ? "Bank" : m}
          </button>
        ))}
      </div>
    </div>
  );
}
