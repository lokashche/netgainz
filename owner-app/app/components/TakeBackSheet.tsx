"use client";

import { useState } from "react";
import PayModes from "@/app/components/PayModes";
import Sheet from "@/app/components/Sheet";
import { Choices, Mark, Sum } from "@/app/components/kit";
import { call, newTap, photoUrl, rs, units, WALK_IN, type Order } from "@/lib/orders";

/** Goods coming back on a bill. ``whole`` cancels it: everything still out comes back. */
export default function TakeBackSheet({
  order,
  whole,
  onClose,
  onDone,
}: {
  order: Order;
  whole: boolean;
  onClose: () => void;
  onDone: (order: Order) => void;
}) {
  const lines = order.items.flatMap((i) => (i.line && i.qty > i.returned ? [{ ...i, line: i.line, left: i.qty - i.returned }] : []));
  const [back, setBack] = useState<Record<string, number>>({});
  const [money, setMoney] = useState<"back" | "keep">("back");
  const [mode, setMode] = useState<string | null>(null);
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const count = (l: { line: string; left: number }) => (whole ? l.left : (back[l.line] ?? 0));
  const everything = lines.every((l) => count(l) === l.left);
  // Everything left is exactly what the bill is still worth; a part is its share, GST and all.
  const worth = everything
    ? order.total - order.returned
    : Math.round(100 * lines.reduce((s, l) => s + count(l) * l.each, 0)) / 100;
  const cleared = Math.min(worth, order.balance);
  const over = Math.max(0, Math.round(100 * (worth - order.balance)) / 100);
  const walkIn = order.customer_name === WALK_IN;

  async function save() {
    if (!(worth > 0)) return setError("How many came back? Add at least one.");
    if (over > 0 && money === "back" && !mode) return setError("Giving it back by cash, UPI, card or bank? Pick one.");
    setBusy(true);
    setError(null);
    const res = await call<Order>("/api/bills/take-back", {
      order: order.name,
      items: whole ? null : lines.filter((l) => count(l) > 0).map((l) => ({ line: l.line, qty: count(l) })),
      money: over > 0 ? money : "back",
      payment_mode: mode ?? "Cash",
      request_id: tap,
    });
    setBusy(false);
    if (res.data) onDone(res.data);
    else setError(res.error);
  }

  const step = "w-11 h-11 text-xl disabled:opacity-30";
  return (
    <Sheet
      open
      title={whole ? "Cancel this bill" : "Take goods back"}
      subtitle={
        whole
          ? "Everything goes back to stock. The bill stays in your list, marked Cancelled."
          : "They go back to stock, and the bill comes down."
      }
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : whole ? "Cancel the bill" : worth > 0 ? `Take back · ${rs(worth)}` : "Take back"}
        </button>
      }
    >
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-3">
          {lines.map((l) => {
            const n = count(l);
            const set = (next: number) => {
              setError(null);
              setBack({ ...back, [l.line]: next });
            };
            return (
              <div key={l.line} className="flex items-center gap-3">
                <Mark name={l.goods_item} size={48} photo={photoUrl(l.goods_item, l.photo)} />
                <span className="flex-1 min-w-0">
                  <span className="block text-[15px] text-[#E6EDEA] leading-snug">{l.goods_item}</span>
                  <span className="block text-sm text-[#9CAAA4]">
                    {whole ? units(l.left, l.unit) : `${units(l.left, l.unit)} on the bill`}
                  </span>
                </span>
                {!whole && (
                  <span className="flex items-center rounded-xl border border-[#4A5851] shrink-0">
                    <button type="button" aria-label={`One less ${l.goods_item}`} disabled={n <= 0} className={`${step} text-[#C9D5CF]`} onClick={() => set(Math.max(0, n - 1))}>
                      −
                    </button>
                    <input
                      aria-label={`How many ${l.goods_item} came back`}
                      className="w-9 h-11 !bg-transparent text-center ng-fig text-base text-[#E6EDEA] focus:outline-none"
                      inputMode="numeric"
                      value={n}
                      onChange={(e) => set(Math.min(l.left, Number(e.target.value.replace(/\D/g, "")) || 0))}
                    />
                    <button type="button" aria-label={`One more ${l.goods_item}`} disabled={n >= l.left} className={`${step} text-[#34D399]`} onClick={() => set(Math.min(l.left, n + 1))}>
                      +
                    </button>
                  </span>
                )}
              </div>
            );
          })}
        </div>
        {worth > 0 && (
          <dl className="flex flex-col gap-2.5 border-t border-[#29352F] pt-4">
            {cleared > 0 && <Sum label="Taken off what they owe" value={rs(cleared)} />}
            {over > 0 && <Sum label="Already paid, so due to them" value={rs(over)} strong />}
          </dl>
        )}
        {over > 0 && !walkIn && (
          <Choices
            label="The money"
            items={[
              { key: "back", label: "Give it back" },
              { key: "keep", label: "Keep for next bill" },
            ]}
            on={money}
            onPick={(k) => {
              setMoney(k);
              setError(null);
            }}
          />
        )}
        {over > 0 && money === "back" && (
          <PayModes
            mode={mode}
            onChange={(m) => {
              setMode(m);
              setError(null);
            }}
          />
        )}
      </div>
    </Sheet>
  );
}
