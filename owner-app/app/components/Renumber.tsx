"use client";

// Asks whether invoices already made should take the owner's new number format. They keep
// their numbers unless the owner reads every change and accepts it.

import { useEffect, useState } from "react";
import Sheet from "@/app/components/Sheet";
import { List, ListRow, Loading } from "@/app/components/kit";
import { call, newTap, rs, shortDay } from "@/lib/orders";
import { many, type NumberFormat, type Renumbering } from "@/lib/numbering";

export default function Renumber({
  format,
  ask,
  onClose,
  onDone,
}: {
  format: NumberFormat;
  /** Just saved, so the first question is whether to do this at all. */
  ask: boolean;
  onClose: () => void;
  onDone: (format: NumberFormat, count: number) => void;
}) {
  const [asking, setAsking] = useState(ask);
  const [data, setData] = useState<Renumbering | null>(null);
  const [start, setStart] = useState("");
  const [first, setFirst] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tap] = useState(newTap);
  const noun = format.document.toLowerCase();

  useEffect(() => {
    if (asking) return;
    let alive = true;
    // Typing a date or a number asks once, when it is finished.
    const wait = setTimeout(() => {
      const query = new URLSearchParams({ document: format.document, start, first });
      void call<Renumbering>(`/api/business/renumber?${query}`).then((res) => {
        if (!alive) return;
        setStale(false);
        if (!res.data) return setError(res.error);
        setError(null);
        setData(res.data);
      });
    }, start || first ? 500 : 0);
    return () => {
      alive = false;
      clearTimeout(wait);
    };
  }, [asking, format.document, start, first]);

  function change(set: (value: string) => void, value: string) {
    set(value);
    setAccepted(false);
    setStale(true);
  }

  async function save() {
    if (!data) return;
    setBusy(true);
    setError(null);
    const res = await call<{ renumbered: number; format: NumberFormat }>("/api/business/renumber", {
      document: format.document,
      start: data.start,
      first: data.first,
      changes: data.changes.length,
      accepted: accepted ? 1 : 0,
      request_id: `${tap}${data.start}${data.first}`,
    });
    setBusy(false);
    if (res.data) onDone(res.data.format, res.data.renumbered);
    else setError(res.error);
  }

  if (asking)
    return (
      <Sheet
        open
        title={`Keep existing ${noun} numbers?`}
        onClose={onClose}
        footer={
          <div className="flex flex-col gap-2">
            <button type="button" onClick={onClose} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
              Keep existing numbers
            </button>
            <button type="button" onClick={() => setAsking(false)} className="ng-btn ng-btn-secondary w-full !min-h-[52px] !text-base">
              Review new numbers
            </button>
          </div>
        }
      >
        <p className="text-[15px] text-[#C9D5CF]">
          The new format is saved for new {noun}s. {many(format.waiting, noun)} from this financial year {format.waiting === 1 ? "has" : "have"} a number in
          an earlier format.
        </p>
        <p className="mt-3 text-[15px] text-[#C9D5CF]">
          Existing {noun}s are not changed unless you choose to renumber them. You can review every new number first.
        </p>
      </Sheet>
    );

  const count = data?.changes.length ?? 0;
  const ready = !!data && !stale && !error && count > 0;
  return (
    <Sheet
      open
      title={`Renumber existing ${noun}s`}
      subtitle="Only the number changes. Dates, amounts, GST and payments stay the same."
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy || !ready || !accepted}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base"
        >
          {busy ? "Renumbering…" : ready ? `Renumber ${many(count, noun)}` : "Renumber"}
        </button>
      }
    >
      {!data && !error && <Loading />}
      {(data || error) && (
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-3">
            <label>
              <span className="ng-label">Dated from</span>
              <input
                type="date"
                className="ng-input ng-fig"
                min={data?.earliest}
                disabled={busy}
                value={start || (data?.start ?? "")}
                onChange={(e) => change(setStart, e.target.value)}
              />
            </label>
            <label>
              <span className="ng-label">First number</span>
              <input
                className="ng-input ng-fig"
                inputMode="numeric"
                autoComplete="off"
                disabled={busy}
                value={first || (stale ? "" : (data?.first ?? ""))}
                onChange={(e) => change(setFirst, e.target.value.replace(/\D/g, "").slice(0, 9))}
              />
            </label>
          </div>
          {ready && (
            <>
              <div className="rounded-xl bg-[#FBBF24]/[0.08] px-4 py-3 text-[15px] text-[#E6EDEA]">
                Customers may hold these {noun}s with the earlier number. It stays on the {noun} as the earlier number, and you can still search for it.
                {data.earlier_months > 0 && (
                  <span className="block mt-2 text-[#FBBF24]">
                    {many(data.earlier_months, noun)} {data.earlier_months === 1 ? "is" : "are"} dated before this month. If you have filed a GST return for
                    those months, ask your accountant before renumbering.
                  </span>
                )}
              </div>
              <List>
                {data.changes.map((c) => (
                  <ListRow
                    key={c.old}
                    title={<span className="ng-fig">{c.new}</span>}
                    sub={`Now ${c.old} · ${c.customer_name}`}
                    right={rs(c.total)}
                    under={shortDay(c.date)}
                  />
                ))}
              </List>
              <label className="flex items-start gap-3 py-2 text-[15px] text-[#E6EDEA]">
                <input
                  type="checkbox"
                  className="mt-0.5 w-5 h-5 shrink-0 accent-[#34D399]"
                  disabled={busy}
                  checked={accepted}
                  onChange={(e) => setAccepted(e.target.checked)}
                />
                I have checked the list and accept the new numbers.
              </label>
            </>
          )}
          {data && !stale && !error && count === 0 && (
            <p className="text-[15px] text-[#9CAAA4]">No {noun} from this date needs a new number.</p>
          )}
        </div>
      )}
    </Sheet>
  );
}
