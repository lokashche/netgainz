"use client";

import { useEffect, useState } from "react";
import Sheet from "@/app/components/Sheet";
import { Loading } from "@/app/components/kit";
import { call } from "@/lib/orders";
import type { Customer, Supplier } from "@/lib/parties";

type Kind = "customer" | "supplier";
/** Searched by phone and not found: that number is the new customer's. */
const isPhone = (typed: string) => /^[\d\s+()-]{6,}$/.test(typed);
const EMPTY = { party_name: "", phone: "", gstin: "", line: "", city: "", pincode: "" };

/** A customer's or supplier's details, typed once. ``name`` opens a saved one to correct. */
export default function PartySheet({
  kind,
  name,
  typed = "",
  onClose,
  onDone,
}: {
  kind: Kind;
  name?: string;
  /** A name or phone number already typed on the form. */
  typed?: string;
  onClose: () => void;
  onDone: (savedAs: string) => void;
}) {
  const [form, setForm] = useState(name ? null : { ...EMPTY, [isPhone(typed) ? "phone" : "party_name"]: typed });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!name) return;
    let alive = true;
    void call<Customer | Supplier>(`/api/parties/${kind}?name=${encodeURIComponent(name)}`).then((res) => {
      if (!alive) return;
      if (!res.data) return setError(res.error);
      const d = res.data;
      setForm({
        party_name: "customer_name" in d ? d.customer_name : d.supplier_name,
        phone: d.mobile_no ?? "",
        gstin: d.gstin ?? "",
        line: d.address.line ?? "",
        city: d.address.city ?? "",
        pincode: d.address.pincode ?? "",
      });
    });
    return () => {
      alive = false;
    };
  }, [kind, name]);

  async function save() {
    if (!form) return;
    if (!form.party_name.trim()) return setError("Enter a name.");
    setBusy(true);
    setError(null);
    const res = await call("/api/parties/save", { kind, name: name ?? null, ...form });
    setBusy(false);
    if (res.error) setError(res.error);
    else onDone(form.party_name.trim().replace(/\s+/g, " "));
  }

  return (
    <Sheet
      open
      title={name ? "Edit details" : kind === "customer" ? "New customer" : "New supplier"}
      subtitle={name ? `Existing ${kind === "customer" ? "invoices" : "bills"} are not changed.` : undefined}
      onClose={onClose}
      error={error}
      footer={
        form && (
          <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
            {busy ? "Saving…" : `Save ${kind}`}
          </button>
        )
      }
    >
      {!form && !error && <Loading />}
      {form && (
        <div className="grid grid-cols-2 gap-x-3 gap-y-4">
          {(
            [
              ["party_name", "Name", "col-span-2", undefined],
              ["phone", "Phone (optional)", "col-span-2", "tel"],
              ["gstin", "GSTIN (optional)", "col-span-2", undefined],
              ["line", "Address (optional)", "col-span-2", undefined],
              ["city", "City", "", undefined],
              ["pincode", "PIN code", "", "numeric"],
            ] as const
          ).map(([key, label, span, mode]) => (
            <label key={key} className={span}>
              <span className="ng-label">{label}</span>
              <input
                className={`ng-input ${key === "gstin" ? "uppercase" : ""}`}
                inputMode={mode}
                value={form[key]}
                onChange={(e) => {
                  setForm({ ...form, [key]: e.target.value });
                  setError(null);
                }}
                autoComplete="off"
              />
            </label>
          ))}
        </div>
      )}
    </Sheet>
  );
}

/** Under a name on a bill: what is saved for them, or the way to save it. */
export function PartyNote({
  kind,
  known,
  typed,
  needs,
  onOpen,
}: {
  kind: Kind;
  known?: { gstin: string | null; mobile_no?: string | null };
  typed: string;
  /** What has to be added before the sale can be saved. */
  needs?: string;
  onOpen: () => void;
}) {
  if (!typed.trim()) return null;
  const saved = known && [known.gstin && `GSTIN ${known.gstin}`, known.mobile_no].filter(Boolean).join(" · ");
  return (
    <div className="flex items-center justify-between gap-3 -mt-1">
      <span className={`text-sm min-w-0 ${needs ? "text-[#FBBF24]" : "text-[#9CAAA4]"}`}>
        {needs ? needs : known ? saved || "No GSTIN or phone saved" : kind === "customer" ? "New customer" : "New supplier. Add the GSTIN if it is on the bill."}
      </span>
      <button type="button" onClick={onOpen} className="shrink-0 min-h-[44px] px-2 -mr-2 text-[15px] text-[#34D399]">
        {needs ? "+ Add address" : known ? "Edit" : "+ Add details"}
      </button>
    </div>
  );
}
