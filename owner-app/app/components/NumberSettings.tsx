"use client";

// How invoices, credit notes, estimates and orders are numbered.

import { useCallback, useEffect, useState } from "react";
import Renumber from "@/app/components/Renumber";
import Sheet from "@/app/components/Sheet";
import { List, ListRow, Problem } from "@/app/components/kit";
import { call } from "@/lib/orders";
import { LONGEST, many, parts, RESTARTS, restartsOn, write, type NumberFormat, type Restart } from "@/lib/numbering";

/** Short enough to stand beside the number on a phone. */
function restarts(f: NumberFormat): string {
  if (f.restart === "Never") return "Never restarts";
  if (f.restart === "Month") return "Restarts monthly";
  if (f.restart === "Quarter") return "Restarts quarterly";
  return `Restarts in ${restartsOn(f.restart, f.year_starts)!.toLocaleDateString("en-IN", { month: "long" })}`;
}

const SHAPE = ["prefix", "suffix", "digits", "leading_zeros", "restart"] as const;
const whole = (text: string) => text.replace(/\D/g, "").slice(0, 9);

function FormatSheet({
  format,
  onClose,
  onDone,
  onRenumber,
}: {
  format: NumberFormat;
  onClose: () => void;
  onDone: (saved: NumberFormat) => void;
  onRenumber: () => void;
}) {
  const [form, setForm] = useState({ ...format, next: String(format.next), digits: String(format.digits) });
  const [into, setInto] = useState<"prefix" | "suffix">("prefix");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (change: Partial<typeof form>) => {
    setForm({ ...form, ...change });
    setError(null);
  };
  const noun = format.document.toLowerCase();
  const how = { ...form, digits: Number(form.digits) || 1 };
  const next = write(how, Number(form.next) || 1, new Date());
  const again = restartsOn(form.restart, form.year_starts);
  const edited = form.next !== String(format.next) || SHAPE.some((key) => String(form[key]) !== String(format[key]));

  async function save() {
    setBusy(true);
    setError(null);
    const res = await call<NumberFormat>("/api/business/numbers", {
      document: form.document,
      prefix: form.prefix,
      suffix: form.suffix,
      digits: Number(form.digits) || 0,
      leading_zeros: form.leading_zeros,
      restart: form.restart,
      next: Number(form.next) || 0,
    });
    setBusy(false);
    if (res.data) onDone(res.data);
    else setError(res.error);
  }

  return (
    <Sheet
      open
      title={`${format.document} number`}
      subtitle={`Applies to new ${noun}s. Existing numbers are not changed.`}
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : "Save"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="rounded-xl bg-[#0B100E] px-4 py-3" aria-live="polite">
          <div className="text-sm text-[#9CAAA4]">Next {noun}</div>
          <div className="ng-fig text-xl text-[#E6EDEA] break-all">{next}</div>
          <div className={`text-sm ${next.length > LONGEST ? "text-[#FCA5A5]" : "text-[#9CAAA4]"}`}>
            {next.length > LONGEST
              ? `${next.length} characters. GST allows ${LONGEST}.`
              : again
                ? `From ${again.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}: ${write(how, 1, again)}`
                : "The number never restarts."}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {(["prefix", "suffix"] as const).map((key) => (
            <label key={key}>
              <span className="ng-label">{key === "prefix" ? "Prefix" : "Suffix (optional)"}</span>
              <input
                className="ng-input ng-fig"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={40}
                value={form[key]}
                onFocus={() => setInto(key)}
                onChange={(e) => set({ [key]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <div>
          <span className="ng-label">Add the date to the {into}</span>
          <div className="flex flex-wrap gap-2">
            {parts(form.year_starts).map((p) => (
              <button
                key={p.word}
                type="button"
                onClick={() => set({ [into]: form[into] + p.word })}
                className="min-h-[44px] rounded-full px-3.5 text-sm text-[#C9D5CF] bg-[#1F2A25] hover:bg-[#26332D]"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <label>
            <span className="ng-label">Next number</span>
            <input className="ng-input ng-fig" inputMode="numeric" autoComplete="off" value={form.next} onChange={(e) => set({ next: whole(e.target.value) })} />
          </label>
          <label>
            <span className="ng-label">Number of digits</span>
            <input
              className="ng-input ng-fig"
              inputMode="numeric"
              autoComplete="off"
              value={form.digits}
              onChange={(e) => set({ digits: whole(e.target.value).slice(0, 2) })}
            />
          </label>
        </div>
        <label className="flex items-center gap-3 min-h-[44px] text-[15px] text-[#E6EDEA]">
          <input
            type="checkbox"
            className="w-5 h-5 accent-[#34D399]"
            checked={!!form.leading_zeros}
            onChange={(e) => set({ leading_zeros: e.target.checked ? 1 : 0 })}
          />
          Fill with zeros in front (e.g. {"1".padStart(Math.min(Number(form.digits) || 1, 10), "0")})
        </label>
        <label>
          <span className="ng-label">Restart numbering from 1</span>
          <select className="ng-input" value={form.restart} onChange={(e) => set({ restart: e.target.value as Restart })}>
            {RESTARTS.map((r) => (
              <option key={r.key} value={r.key}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        {format.waiting > 0 && !edited && (
          <button type="button" onClick={onRenumber} className="ng-btn ng-btn-secondary w-full !min-h-[52px]">
            Renumber existing {noun}s
          </button>
        )}
      </div>
    </Sheet>
  );
}

export default function NumberSettings() {
  const [formats, setFormats] = useState<NumberFormat[]>([]);
  const [open, setOpen] = useState<NumberFormat | null>(null);
  const [renumber, setRenumber] = useState<{ format: NumberFormat; ask: boolean } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = useCallback(() => {
    setOpen(null);
    setRenumber(null);
  }, []);
  const put = (saved: NumberFormat) => setFormats(formats.map((f) => (f.document === saved.document ? saved : f)));

  useEffect(() => {
    let alive = true;
    void call<NumberFormat[]>("/api/business/numbers").then((res) => {
      if (!alive) return;
      if (res.data) setFormats(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <section className="ng-card p-4 flex flex-col gap-4">
      <div>
        <h2 className="text-[17px] font-medium text-[#E6EDEA]">Document numbers</h2>
        <p className="text-sm text-[#9CAAA4]">Prefix, suffix, digits and when numbering restarts. The next number is shown for each.</p>
      </div>
      <Problem>{error}</Problem>
      {note && (
        <p role="status" className="text-[15px] text-[#34D399]">
          {note}
        </p>
      )}
      {formats.length > 0 && (
        <List>
          {formats.map((f) => (
            <ListRow
              key={f.document}
              onClick={() => {
                setNote(null);
                setOpen(f);
              }}
              title={f.document}
              sub={restarts(f)}
              right={f.example}
              under="Edit"
              tone="good"
            />
          ))}
        </List>
      )}
      {open && (
        <FormatSheet
          format={open}
          onClose={close}
          onRenumber={() => {
            setRenumber({ format: open, ask: false });
            setOpen(null);
          }}
          onDone={(saved) => {
            put(saved);
            close();
            // Asked once for each new format; afterwards it is a button on the format.
            if (saved.waiting > 0 && SHAPE.some((key) => saved[key] !== open[key])) setRenumber({ format: saved, ask: true });
          }}
        />
      )}
      {renumber && (
        <Renumber
          format={renumber.format}
          ask={renumber.ask}
          onClose={close}
          onDone={(saved, count) => {
            put(saved);
            close();
            setNote(`${many(count, saved.document.toLowerCase())} renumbered. The next number is ${saved.example}.`);
          }}
        />
      )}
    </section>
  );
}
