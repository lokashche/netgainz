"use client";

import type { Place } from "@/lib/parties";

const FIELDS = [
  ["line", "Delivery address", "col-span-2"],
  ["city", "City", ""],
  ["pincode", "PIN code", ""],
] as const;

/** Where the goods go. Nothing is typed when that is the customer's own address. */
export default function DeliveryField({
  value,
  addressed,
  onChange,
}: {
  value: Place | null;
  /** Whether an address is saved for the customer. */
  addressed: boolean;
  onChange: (place: Place | null) => void;
}) {
  return (
    <div role="group" aria-label="Delivery address">
      <div className="flex items-center justify-between gap-3">
        <span className="min-w-0 text-[15px] text-[#E6EDEA]">
          Deliver to
          {!value && (
            <span className="block text-sm text-[#9CAAA4]">{addressed ? "Same as customer's address" : "Not added"}</span>
          )}
        </span>
        <button
          type="button"
          onClick={() => onChange(value ? null : { line: "", city: "", pincode: "" })}
          className="shrink-0 min-h-[44px] px-2 -mr-2 text-[15px] text-[#34D399]"
        >
          {value ? "Remove" : addressed ? "Change" : "+ Add delivery address"}
        </button>
      </div>
      {value && (
        <div className="grid grid-cols-2 gap-x-3 gap-y-4 mt-1">
          {FIELDS.map(([key, label, span]) => (
            <label key={key} className={span}>
              <span className="ng-label">{label}</span>
              <input
                className="ng-input"
                inputMode={key === "pincode" ? "numeric" : undefined}
                maxLength={key === "pincode" ? 6 : 140}
                value={value[key]}
                onChange={(e) => onChange({ ...value, [key]: e.target.value })}
                autoComplete="off"
              />
            </label>
          ))}
        </div>
      )}
    </div>
  );
}
