"use client";

import { useState } from "react";
import Sheet from "@/app/components/Sheet";
import { NumInput } from "@/app/components/kit";
import { call, newTap, rs } from "@/lib/orders";
import { todayString } from "@/lib/slots";

/** One unpaid invoice or bill from before the business used the app. */
export default function OpeningSheet({
  kind,
  party,
  partyName,
  onClose,
  onDone,
}: {
  kind: "customer" | "supplier";
  party: string;
  partyName: string;
  onClose: () => void;
  onDone: (amount: number) => void;
}) {
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayString);
  const [number, setNumber] = useState("");
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const paper = kind === "customer" ? "invoice" : "bill";
  const value = Number(amount) || 0;

  async function save() {
    if (!(value > 0)) return setError("Enter the balance due.");
    if (!date) return setError(`Enter the ${paper} date.`);
    setBusy(true);
    setError(null);
    const res = await call("/api/parties/opening-add", { kind, party, amount: value, date, number, request_id: tap });
    setBusy(false);
    if (res.error) setError(res.error);
    else onDone(value);
  }

  return (
    <Sheet
      open
      title="Add opening balance"
      subtitle={
        kind === "customer"
          ? `An amount ${partyName} owed before you started using this app. It is not counted as a sale.`
          : `An amount you owed ${partyName} before you started using this app. Stock does not change.`
      }
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : value > 0 ? `Save opening balance · ${rs(value)}` : "Save opening balance"}
        </button>
      }
    >
      <div className="flex flex-col gap-4" onChange={() => setError(null)}>
        <label>
          <span className="ng-label">Balance due, including GST</span>
          <NumInput value={amount} onChange={setAmount} />
        </label>
        <label>
          <span className="ng-label">{kind === "customer" ? "Invoice date" : "Bill date"}</span>
          <input type="date" className="ng-input ng-fig" max={todayString()} value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>
          <span className="ng-label">{kind === "customer" ? "Invoice number (optional)" : "Bill number (optional)"}</span>
          <input className="ng-input" autoComplete="off" maxLength={140} value={number} onChange={(e) => setNumber(e.target.value)} />
        </label>
        <p className="text-sm text-[#9CAAA4]">Add each unpaid {paper} separately, so payments and due dates stay correct.</p>
      </div>
    </Sheet>
  );
}
