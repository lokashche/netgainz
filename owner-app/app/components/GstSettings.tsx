"use client";

// How long an HSN code must be on this business's invoices, and the items it stops.

import { useCallback, useState } from "react";
import Sheet from "@/app/components/Sheet";
import { List, ListRow, Problem } from "@/app/components/kit";
import { call } from "@/lib/orders";

export type ShortCode = { name: string; goods_name: string; gst_hsn_code: string | null };

const DIGITS = [
  [4, "Turnover up to ₹5 crore in the previous financial year"],
  [6, "Turnover above ₹5 crore in the previous financial year"],
  [8, "Full code, for exports or if your accountant asks for it"],
] as const;

/** One full code for the items that share a short one; any that differ are unticked. */
function CodeSheet({ items, need, onClose, onDone }: { items: ShortCode[]; need: number; onClose: () => void; onDone: (names: string[]) => void }) {
  const short = items[0].gst_hsn_code ?? "";
  const [code, setCode] = useState(short);
  const [skip, setSkip] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const names = items.map((g) => g.name).filter((n) => !skip.includes(n));

  async function save() {
    setBusy(true);
    setError(null);
    const res = await call("/api/goods/hsn", { goods_items: names, gst_hsn_code: code });
    setBusy(false);
    if (res.error !== undefined) setError(res.error);
    else onDone(names);
  }
  return (
    <Sheet
      open
      title={short ? `Replace code ${short}` : "Enter the HSN/SAC code"}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy || !code.trim() || !names.length}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base"
        >
          {busy ? "Saving…" : `Save for ${names.length} ${names.length === 1 ? "item" : "items"}`}
        </button>
      }
    >
      <label>
        <span className="ng-label">HSN/SAC code, at least {code.trim().startsWith("99") ? Math.min(need, 6) : need} digits</span>
        <input
          className="ng-input ng-fig"
          inputMode="numeric"
          autoComplete="off"
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            setError(null);
          }}
        />
      </label>
      <p className="mt-4 mb-1 text-sm text-[#9CAAA4]">Untick any item that needs a different code.</p>
      {items.map((g) => (
        <label key={g.name} className="flex items-center gap-3 min-h-[44px] text-[15px] text-[#E6EDEA]">
          <input
            type="checkbox"
            className="w-5 h-5 shrink-0 accent-[#34D399]"
            checked={!skip.includes(g.name)}
            onChange={(e) => setSkip(e.target.checked ? skip.filter((n) => n !== g.name) : [...skip, g.name])}
          />
          <span className="min-w-0 truncate">{g.goods_name}</span>
        </label>
      ))}
    </Sheet>
  );
}

export default function GstSettings(from: { digits: number; short: ShortCode[] }) {
  const [now, setNow] = useState(from);
  const [busy, setBusy] = useState<number | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = useCallback(() => setOpen(null), []);

  const groups = new Map<string, ShortCode[]>();
  for (const g of now.short) {
    const code = g.gst_hsn_code ?? "";
    groups.set(code, [...(groups.get(code) ?? []), g]);
  }

  async function pick(digits: number) {
    setBusy(digits);
    setError(null);
    const res = await call<{ hsn_digits: number; short_hsn: ShortCode[] }>("/api/business/hsn", { digits });
    setBusy(null);
    if (res.data) setNow({ digits: res.data.hsn_digits, short: res.data.short_hsn });
    else setError(res.error);
  }

  return (
    <section className="ng-card p-4 flex flex-col gap-4">
      <div>
        <h2 className="text-[17px] font-medium text-[#E6EDEA]">GST: HSN code length</h2>
        <p className="text-sm text-[#9CAAA4]">
          The least number of digits an item&apos;s HSN code must have to be invoiced. Service (SAC) codes never need more than 6.
          Existing invoices keep the code they were made with.
        </p>
      </div>
      <div className="flex flex-col gap-2" role="group" aria-label="HSN code length">
        {DIGITS.map(([digits, when]) => (
          <button
            key={digits}
            type="button"
            disabled={busy !== null}
            aria-pressed={now.digits === digits}
            onClick={() => void pick(digits)}
            className={`px-4 py-3 rounded-xl border text-left ${now.digits === digits ? "border-[#34D399] bg-[#34D399]/[0.1]" : "border-[#4A5851]"}`}
          >
            <span className={`block text-base ${now.digits === digits ? "text-[#34D399] font-medium" : "text-[#E6EDEA]"}`}>
              {busy === digits ? "Saving…" : `${digits} digits`}
            </span>
            <span className="block text-sm text-[#9CAAA4]">{when}</span>
          </button>
        ))}
      </div>
      <Problem>{error}</Problem>
      {now.short.length > 0 && (
        <div className="flex flex-col gap-2">
          <p className="text-[15px] text-[#FBBF24]">
            {now.short.length === 1 ? "1 item has" : `${now.short.length} items have`} a shorter code. Enter the full code before invoicing{" "}
            {now.short.length === 1 ? "it" : "them"}.
          </p>
          <List>
            {[...groups].map(([code, items]) => (
              <ListRow
                key={code}
                onClick={() => setOpen(code)}
                title={code || "No code"}
                sub={items.map((g) => g.goods_name).join(", ")}
                right={`${items.length} ${items.length === 1 ? "item" : "items"}`}
                under="Edit"
                tone="good"
              />
            ))}
          </List>
        </div>
      )}
      {open !== null && groups.has(open) && (
        <CodeSheet
          items={groups.get(open)!}
          need={now.digits}
          onClose={close}
          onDone={(names) => {
            setNow({ ...now, short: now.short.filter((g) => !names.includes(g.name)) });
            close();
          }}
        />
      )}
    </section>
  );
}
