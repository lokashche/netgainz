"use client";

import { useCallback, useState } from "react";
import ReasonSheet from "@/app/components/ReasonSheet";
import { day, rs, type Payment } from "@/lib/orders";

/** Payments on one invoice or bill. The owner can reverse one entered by mistake; it stays listed. */
export default function PaymentList({
  title,
  payments,
  tone = "text-[#E6EDEA]",
  canReverse,
  onReversed,
}: {
  title: string;
  payments: Payment[];
  tone?: string;
  canReverse: boolean;
  onReversed: () => void;
}) {
  const [undo, setUndo] = useState<Payment | null>(null);
  const close = useCallback(() => setUndo(null), []);
  if (!payments.length) return null;
  return (
    <section className="ng-card p-4 flex flex-col gap-1" aria-label={title}>
      <h2 className="text-[15px] font-medium text-[#E6EDEA]">{title}</h2>
      <ul className="flex flex-col divide-y divide-[#29352F]">
        {payments.map((p, i) => (
          <li key={p.name ?? i} className="py-2.5 flex items-start justify-between gap-3">
            <span className="min-w-0">
              <span className={`block text-[15px] ${p.reversed ? "text-[#9CAAA4]" : "text-[#E6EDEA]"}`}>
                {[day(p.date), p.mode].filter(Boolean).join(" · ")}
              </span>
              {p.reference && <span className="block text-sm text-[#9CAAA4] break-words">Ref. {p.reference}</span>}
              {p.reversed && (
                <span className="block text-sm text-[#FCA5A5] break-words">{["Reversed", p.reason].filter(Boolean).join(": ")}</span>
              )}
            </span>
            <span className="shrink-0 flex flex-col items-end">
              <span className={`ng-fig text-[15px] ${p.reversed ? "line-through text-[#9CAAA4]" : tone}`}>{rs(p.amount)}</span>
              {canReverse && p.name && !p.reversed && (
                <button
                  type="button"
                  aria-label={`Reverse payment of ${rs(p.amount)}`}
                  onClick={() => setUndo(p)}
                  className="min-h-[44px] -mb-2.5 pl-4 text-sm text-[#C9D5CF] hover:text-[#E6EDEA] underline underline-offset-4"
                >
                  Reverse
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {undo && (
        <ReasonSheet
          title="Reverse payment"
          note={`${rs(undo.amount)} on ${day(undo.date)} will be due again. The entry stays in the list as Reversed. No money is transferred.`}
          action={`Reverse payment · ${rs(undo.amount)}`}
          placeholder="e.g. Wrong amount entered"
          path="/api/parties/reverse"
          body={{ payment: undo.name }}
          onClose={close}
          onDone={() => {
            setUndo(null);
            onReversed();
          }}
        />
      )}
    </section>
  );
}
