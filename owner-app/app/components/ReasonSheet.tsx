"use client";

import { useState } from "react";
import Sheet from "@/app/components/Sheet";
import { call, newTap } from "@/lib/orders";

/** Undoing something already in the books: say why, then confirm. */
export default function ReasonSheet({
  title,
  note,
  action,
  placeholder,
  path,
  body,
  onClose,
  onDone,
}: {
  title: string;
  note: string;
  action: string;
  placeholder: string;
  path: string;
  body: Record<string, unknown>;
  onClose: () => void;
  onDone: () => void;
}) {
  const [reason, setReason] = useState("");
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!reason.trim()) return setError("Enter a reason.");
    setBusy(true);
    setError(null);
    const res = await call(path, { ...body, reason, request_id: tap });
    setBusy(false);
    if (res.error) setError(res.error);
    else onDone();
  }

  return (
    <Sheet
      open
      title={title}
      subtitle={note}
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : action}
        </button>
      }
    >
      <label>
        <span className="ng-label">Reason</span>
        <input
          className="ng-input"
          value={reason}
          maxLength={500}
          placeholder={placeholder}
          onChange={(e) => {
            setReason(e.target.value);
            setError(null);
          }}
        />
      </label>
    </Sheet>
  );
}
