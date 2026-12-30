"use client";

import { useState } from "react";
import Sheet from "@/app/components/Sheet";
import PayModes from "@/app/components/PayModes";
import PayReference from "@/app/components/PayReference";
import { NumInput, Problem } from "@/app/components/kit";
import { call, newTap, rs } from "@/lib/orders";
import { todayString } from "@/lib/slots";

/** Money in from a customer, or out to a supplier. */
export default function MoneySheet({
  title,
  note,
  owed,
  verb,
  path,
  body,
  onClose,
  onDone,
}: {
  title: string;
  note: string;
  owed: number;
  verb: "Receive payment" | "Record payment";
  path: string;
  body: Record<string, unknown>;
  onClose: () => void;
  onDone: (amount: number) => void;
}) {
  const [amount, setAmount] = useState(String(owed));
  const [mode, setMode] = useState<string | null>(null);
  const [paidOn, setPaidOn] = useState(todayString);
  const [reference, setReference] = useState("");
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const value = Number(amount) || 0;

  async function save() {
    if (!(value > 0)) return setError("Enter an amount.");
    if (!mode) return setError("Select a payment mode.");
    if (!paidOn) return setError("Enter the payment date.");
    setBusy(true);
    setError(null);
    const res = await call(path, {
      ...body,
      amount: value,
      payment_mode: mode,
      paid_on: paidOn,
      reference: mode === "Cash" ? "" : reference,
      request_id: tap,
    });
    setBusy(false);
    if (res.error) setError(res.error);
    else onDone(value);
  }

  return (
    <Sheet
      open
      title={title}
      subtitle={note}
      onClose={onClose}
      footer={
        <div className="flex flex-col gap-3">
          <Problem>{error}</Problem>
          <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
            {busy ? "Saving…" : `${verb} · ${rs(value)}`}
          </button>
        </div>
      }
    >
      <div className="flex flex-col gap-4">
        <label>
          <span className="ng-label">Amount</span>
          <NumInput
            className="!min-h-[60px] !text-[26px]"
            value={amount}
            onChange={(v) => {
              setAmount(v);
              setError(null);
            }}
          />
          {value > 0 && value < owed && (
            <span className="block mt-1.5 text-sm text-[#9CAAA4]">Balance due after this payment: {rs(owed - value)}</span>
          )}
        </label>
        <PayModes
          mode={mode}
          onChange={(m) => {
            setMode(m);
            setError(null);
          }}
        />
        <PayReference mode={mode} value={reference} onChange={setReference} />
        <label>
          <span className="ng-label">Payment date</span>
          <input
            type="date"
            className="ng-input"
            value={paidOn}
            max={todayString()}
            onChange={(e) => {
              setPaidOn(e.target.value);
              setError(null);
            }}
          />
        </label>
      </div>
    </Sheet>
  );
}
