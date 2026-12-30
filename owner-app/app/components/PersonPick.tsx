"use client";

// Picking someone already saved, wherever a sale or a cost needs a name.

import { useCallback, useEffect, useState } from "react";
import { NamePick } from "@/app/components/kit";
import { call, matches } from "@/lib/orders";
import type { Person } from "@/lib/parties";

function useList<T>(path: string): [T[], () => void] {
  const [list, setList] = useState<T[]>([]);
  const load = useCallback(async () => {
    // A login that may not see the list simply types the name.
    const res = await call<T[]>(path);
    if (Array.isArray(res.data)) setList(res.data);
  }, [path]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  return [list, load];
}

/** A name to type, with saved customers and members offered as it is typed. */
export default function PersonPick({
  label,
  text,
  picked,
  phone = "",
  placeholder,
  onType,
  onPick,
}: {
  label: string;
  text: string;
  picked: Person | null;
  /** Kept with the name when it is saved. */
  phone?: string;
  placeholder?: string;
  /** Something else was typed: whoever was picked no longer applies. */
  onType: (text: string) => void;
  onPick: (person: Person) => void;
}) {
  const [people, reload] = useList<Person>("/api/parties/people");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const typed = text.trim();
  const begins = (p: Person) => p.customer_name.toLowerCase().startsWith(typed.toLowerCase());
  const hits =
    picked || typed.length < 2
      ? []
      : people
          .filter((p) => matches(`${p.customer_name} ${p.phone ?? ""} ${p.member_code ?? ""}`, typed))
          // Names that begin with what was typed come before names that only contain it.
          .sort((a, b) => Number(begins(b)) - Number(begins(a)))
          .slice(0, 5);
  // A phone number is a search, not a name to save.
  const canSave =
    !picked &&
    typed.length >= 2 &&
    /\p{L}/u.test(typed) &&
    !hits.some((p) => p.customer_name.toLowerCase() === typed.toLowerCase());

  async function save() {
    setBusy(true);
    setError(null);
    const res = await call<{ name: string; customer_name: string }>("/api/parties/save", {
      kind: "customer",
      party_name: typed,
      phone: phone.trim() || null,
    });
    setBusy(false);
    if (!res.data) return setError(res.error ?? null);
    onPick({ ...res.data, phone: phone.trim() || null, member: null, member_code: null });
    reload();
  }

  return (
    <div>
      <label>
        <span className="ng-label">{label}</span>
        <input
          className="ng-input"
          value={text}
          onChange={(e) => {
            setError(null);
            onType(e.target.value);
          }}
          placeholder={placeholder}
          autoComplete="off"
        />
      </label>
      {picked && (
        <p className="mt-1.5 text-sm text-[#34D399]">
          ✓ {picked.member ? "Member" : "Saved customer"}
          {picked.phone && <span className="text-[#9CAAA4]"> · {picked.phone}</span>}
        </p>
      )}
      {(hits.length > 0 || canSave) && (
        <ul className="mt-1.5 rounded-lg border border-[#232D28] overflow-hidden divide-y divide-[#232D28]">
          {hits.map((p) => (
            <li key={p.name}>
              <button
                type="button"
                onClick={() => onPick(p)}
                className="w-full flex items-center justify-between gap-3 px-3 min-h-[44px] text-left hover:bg-[#E6EDEA]/[0.05]"
              >
                <span className="text-[15px] text-[#E6EDEA] truncate">{p.customer_name}</span>
                <span className="text-sm text-[#9CAAA4] shrink-0">
                  {[p.phone, p.member && "Member"].filter(Boolean).join(" · ")}
                </span>
              </button>
            </li>
          ))}
          {canSave && (
            <li>
              <button
                type="button"
                disabled={busy}
                onClick={save}
                className="w-full px-3 min-h-[44px] text-left text-[15px] text-[#34D399] hover:bg-[#E6EDEA]/[0.05] truncate"
              >
                {busy ? "Saving…" : `+ Save “${typed}” as a customer`}
              </button>
            </li>
          )}
        </ul>
      )}
      {error && (
        <p role="alert" className="mt-1.5 text-sm text-[#FCA5A5]">
          {error}
        </p>
      )}
    </div>
  );
}

/** Who was paid: any name can be typed, with the saved suppliers offered. */
export function SupplierPick(props: {
  label: string;
  value: string;
  onChange: (name: string) => void;
  placeholder?: string;
}) {
  const [suppliers] = useList<{ name: string; supplier_name: string }>("/api/parties/supplier-names");
  return <NamePick {...props} known={suppliers.map((s) => s.supplier_name)} />;
}
