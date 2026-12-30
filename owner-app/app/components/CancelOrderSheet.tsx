"use client";

import { useState } from "react";
import PayModes from "@/app/components/PayModes";
import PayReference from "@/app/components/PayReference";
import Sheet from "@/app/components/Sheet";
import { Choices, Sum } from "@/app/components/kit";
import { call, newTap, rs, type Order } from "@/lib/orders";

/** The customer called an order off before delivery. */
export default function CancelOrderSheet({
  order,
  onClose,
  onDone,
}: {
  order: Order;
  onClose: () => void;
  onDone: (order: Order) => void;
}) {
  const [money, setMoney] = useState<"back" | "keep">("back");
  const [mode, setMode] = useState<string | null>(null);
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refunds = order.paid > 0 && money === "back";

  async function save() {
    if (refunds && !mode) return setError("Select a payment mode for the refund.");
    if (!reason.trim()) return setError("Enter the reason for cancelling.");
    setBusy(true);
    setError(null);
    const res = await call<Order>("/api/orders/cancel", {
      order: order.name,
      reason,
      money,
      payment_mode: mode ?? "Cash",
      reference: refunds && mode !== "Cash" ? reference : "",
      request_id: tap,
    });
    setBusy(false);
    if (res.data) onDone(res.data);
    else setError(res.error);
  }

  return (
    <Sheet
      open
      title="Cancel order"
      subtitle="Reserved items become available again. The order stays in the list as Cancelled."
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : refunds ? `Cancel order, refund ${rs(order.paid)}` : "Cancel order"}
        </button>
      }
    >
      <div className="flex flex-col gap-5">
        {order.paid > 0 && (
          <>
            <dl>
              <Sum label="Advance received" value={rs(order.paid)} strong />
            </dl>
            <Choices
              label="Advance"
              items={[
                { key: "back", label: "Refund now" },
                { key: "keep", label: "Keep as credit" },
              ]}
              on={money}
              onPick={(k) => {
                setMoney(k);
                setError(null);
              }}
            />
          </>
        )}
        {refunds && (
          <PayModes
            mode={mode}
            onChange={(m) => {
              setMode(m);
              setError(null);
            }}
          />
        )}
        {refunds && <PayReference mode={mode} value={reference} onChange={setReference} />}
        <label>
          <span className="ng-label">Reason</span>
          <input
            className="ng-input"
            value={reason}
            maxLength={500}
            placeholder="e.g. Event postponed"
            onChange={(e) => {
              setReason(e.target.value);
              setError(null);
            }}
          />
        </label>
      </div>
    </Sheet>
  );
}
