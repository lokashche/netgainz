"use client";

// The spaces rented by the slot — turfs, courts, a room — and what each costs.
//
// One hourly price is enough to start. The rate card is for the hours that cost
// more or less than that: floodlit evenings, weekends, a quiet weekday morning.
// A booking's price is worked out from it, and the desk can still change it.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Sheet from "@/app/components/Sheet";
import BranchSelect from "@/app/components/BranchSelect";
import NotReady from "@/app/components/NotReady";
import { extractFrappeError, NOT_READY } from "@/lib/frappe";
import { clock, toMinutes } from "@/lib/slots";
import type {
  BookingReport,
  Facility,
  FacilityDayType,
  FacilityRate,
  GymSettings,
} from "@/lib/types";

const DAY_TYPES: FacilityDayType[] = ["All days", "Weekdays", "Weekends"];

function rs(value: number): string {
  const whole = Math.abs(value % 1) < 0.005;
  return `₹${value.toLocaleString("en-IN", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  })}`;
}

/** "18:00:00" or "6:00:00" -> "18:00", the form a time input wants. */
function hhmm(time?: string): string {
  if (!time) return "";
  const [h, m] = time.split(":");
  return `${h.padStart(2, "0")}:${(m ?? "00").padStart(2, "0")}`;
}

function hours(f: Pick<Facility, "opens_at" | "closes_at">): string {
  const open = toMinutes(f.opens_at || "06:00:00");
  const close = toMinutes(f.closes_at || "23:00:00");
  return `${clock(open)} – ${clock(close)}${close <= open ? " (next day)" : ""}`;
}

type RateDraft = { day_type: FacilityDayType; from: string; to: string; rate: string };

async function readError(res: Response): Promise<string> {
  const body = await res.json().catch(() => null);
  return extractFrappeError(body ?? {}) ?? `Something went wrong (${res.status}).`;
}

// ── Add / edit ──────────────────────────────────────────────────────────────

function FacilitySheet({
  facility,
  term,
  onClose,
  onDone,
}: {
  /** null = a new one. */
  facility: Facility | null;
  term: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const isNew = !facility;
  const [name, setName] = useState(facility?.facility_name ?? "");
  const [kind, setKind] = useState(facility?.kind ?? "");
  const [rate, setRate] = useState(facility ? String(facility.rate_per_hour) : "");
  const [slot, setSlot] = useState(facility?.slot_minutes === 30 ? 30 : 60);
  const [opens, setOpens] = useState(hhmm(facility?.opens_at) || "06:00");
  const [closes, setCloses] = useState(hhmm(facility?.closes_at) || "23:00");
  const [active, setActive] = useState(facility ? facility.is_active === 1 : true);
  const [branch, setBranch] = useState(facility?.branch ?? "");
  const [rates, setRates] = useState<RateDraft[]>(
    (facility?.rates ?? []).map((r: FacilityRate) => ({
      day_type: r.day_type,
      from: hhmm(r.from_time),
      to: hhmm(r.to_time),
      rate: String(r.rate_per_hour),
    }))
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function patchRate(i: number, patch: Partial<RateDraft>) {
    setRates((rows) => rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  }

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError(`Give the ${term.toLowerCase()} a name.`);
      return;
    }
    if (!(Number(rate) > 0)) {
      setError("Enter the usual price for one hour.");
      return;
    }
    const cleanRates = rates.filter((r) => r.from && r.to && Number(r.rate) > 0);
    if (cleanRates.length !== rates.length) {
      setError("Finish or remove the empty row in the rate card.");
      return;
    }

    setBusy(true);
    try {
      const payload = {
        ...(isNew ? { facility_name: name.trim() } : {}),
        kind: kind.trim(),
        rate_per_hour: Number(rate),
        slot_minutes: slot,
        opens_at: `${opens}:00`,
        closes_at: `${closes}:00`,
        is_active: active ? 1 : 0,
        ...(branch ? { branch } : {}),
        rates: cleanRates.map((r) => ({
          day_type: r.day_type,
          from_time: `${r.from}:00`,
          to_time: `${r.to}:00`,
          rate_per_hour: Number(r.rate),
        })),
      };
      const res = await fetch(
        isNew ? "/api/facilities" : `/api/facilities/${encodeURIComponent(facility.name)}`,
        {
          method: isNew ? "POST" : "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      );
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(isNew ? `${name.trim()} added.` : `${name.trim()} saved.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title={isNew ? `Add a ${term.toLowerCase()}` : name}
      subtitle={isNew ? "A name and an hourly price are enough to start." : undefined}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          onClick={save}
          disabled={busy}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : isNew ? `Add ${term.toLowerCase()}` : "Save"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        {isNew && (
          <div>
            <label className="ng-label" htmlFor="fc-name">
              Name
            </label>
            <input
              id="fc-name"
              className="ng-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={`${term} A`}
              autoComplete="off"
            />
          </div>
        )}
        <div>
          <label className="ng-label" htmlFor="fc-kind">
            What it is
          </label>
          <input
            id="fc-kind"
            className="ng-input"
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            placeholder="Football 5-a-side, cricket nets…"
            autoComplete="off"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="fc-rate">
              Price per hour
            </label>
            <input
              id="fc-rate"
              className="ng-input font-mono"
              inputMode="decimal"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
              placeholder="1000"
            />
          </div>
          <div>
            <span className="ng-label">Booked in steps of</span>
            <div className="flex rounded-lg border border-[#232D28] overflow-hidden">
              {[30, 60].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setSlot(s)}
                  aria-pressed={slot === s}
                  className={`flex-1 min-h-[44px] text-sm border-l border-[#232D28] first:border-l-0 transition-colors ${
                    slot === s
                      ? "text-[#34D399] bg-[#34D399]/[0.08] shadow-[inset_0_0_0_1px_#34D399]"
                      : "text-[#8A9791]"
                  }`}
                >
                  {s === 60 ? "1 hour" : "30 min"}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="ng-label" htmlFor="fc-opens">
              Opens
            </label>
            <input
              id="fc-opens"
              type="time"
              className="ng-input [color-scheme:dark]"
              value={opens}
              onChange={(e) => setOpens(e.target.value)}
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="fc-closes">
              Closes
            </label>
            <input
              id="fc-closes"
              type="time"
              className="ng-input [color-scheme:dark]"
              value={closes}
              onChange={(e) => setCloses(e.target.value)}
            />
          </div>
        </div>
        {closes && opens && closes <= opens && (
          <p className="text-xs text-[#8A9791] -mt-2">
            Closing at or before the opening time means it stays open past midnight.
          </p>
        )}

        <BranchSelect value={branch} onChange={setBranch} />

        {/* The rate card */}
        <div className="rounded-lg bg-[#0F1512] p-3.5 flex flex-col gap-3">
          <div>
            <div className="text-sm text-[#E6EDEA]">Rate card</div>
            <p className="text-xs text-[#8A9791] mt-0.5">
              Hours that cost something other than {Number(rate) > 0 ? rs(Number(rate)) : "the usual price"}.
              Leave it empty if every hour costs the same.
            </p>
          </div>
          {rates.map((r, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr] gap-2 pb-3 border-b border-[#232D28]">
              <select
                aria-label="Which days"
                className="ng-input col-span-2"
                value={r.day_type}
                onChange={(e) => patchRate(i, { day_type: e.target.value as FacilityDayType })}
              >
                {DAY_TYPES.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
              <input
                aria-label="From"
                type="time"
                className="ng-input [color-scheme:dark]"
                value={r.from}
                onChange={(e) => patchRate(i, { from: e.target.value })}
              />
              <input
                aria-label="To"
                type="time"
                className="ng-input [color-scheme:dark]"
                value={r.to}
                onChange={(e) => patchRate(i, { to: e.target.value })}
              />
              <input
                aria-label="Price per hour"
                className="ng-input font-mono"
                inputMode="decimal"
                placeholder="Price per hour"
                value={r.rate}
                onChange={(e) => patchRate(i, { rate: e.target.value })}
              />
              <button
                type="button"
                className="ng-btn ng-btn-ghost !text-[#8A9791] justify-self-end"
                onClick={() => setRates((rows) => rows.filter((_, j) => j !== i))}
              >
                Remove
              </button>
            </div>
          ))}
          <button
            type="button"
            className="ng-btn ng-btn-secondary self-start text-[13px]"
            onClick={() =>
              setRates((rows) => [
                ...rows,
                { day_type: "All days", from: "18:00", to: closes || "23:00", rate: "" },
              ])
            }
          >
            + Add a time band
          </button>
        </div>

        <label className="flex items-center justify-between gap-3 min-h-[44px] cursor-pointer">
          <span>
            <span className="block text-sm text-[#E6EDEA]">Open for bookings</span>
            <span className="block text-xs text-[#8A9791]">
              Switch off while it is closed for repairs; its past bookings stay.
            </span>
          </span>
          <input
            type="checkbox"
            checked={active}
            onChange={(e) => setActive(e.target.checked)}
            className="w-5 h-5 accent-[#34D399]"
          />
        </label>

      </div>
    </Sheet>
  );
}

// ── The list ────────────────────────────────────────────────────────────────

export default function FacilitiesPage() {
  const [list, setList] = useState<Facility[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [term, setTerm] = useState({ singular: "Turf", plural: "Turfs" });
  const [report, setReport] = useState<BookingReport | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // undefined = closed, null = adding, a Facility = editing it.
  const [editing, setEditing] = useState<Facility | null | undefined>(undefined);

  const load = useCallback(async () => {
    const res = await fetch("/api/facilities");
    if (!res.ok) {
      setError(await readError(res));
    } else {
      setError(null);
      const body = (await res.json()) as { data?: Facility[] };
      setList(body.data ?? []);
    }
    setLoading(false);
    const rep = await fetch("/api/facility-bookings/report?months=3");
    if (rep.ok) {
      const body = (await rep.json()) as BookingReport | null;
      setReport(body && Array.isArray(body.facilities) ? body : null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await load();
      const res = await fetch("/api/settings");
      if (!res.ok) return;
      const body = (await res.json()) as { data?: GymSettings };
      setTerm({
        singular: body.data?.facility_term_singular || "Turf",
        plural: body.data?.facility_term_plural || "Turfs",
      });
    })();
  }, [load]);

  // The list leaves the rate card out; fetch the whole record before editing.
  async function openForEdit(f: Facility) {
    const res = await fetch(`/api/facilities/${encodeURIComponent(f.name)}`);
    if (!res.ok) {
      setError(await readError(res));
      return;
    }
    const body = (await res.json()) as { data?: Facility };
    setEditing(body.data ?? f);
  }

  const earned = new Map((report?.facilities ?? []).map((r) => [r.facility, r]));

  if (error === NOT_READY) {
    return (
      <NotReady
        what="Slot bookings"
        purpose="The turfs, courts or rooms you rent by the hour, their prices and opening hours."
      />
    );
  }


  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Setup</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            {term.plural}
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5 max-w-[52ch]">
            What you rent out by the slot, what each costs, and when it is open.
          </p>
        </div>
        <button type="button" className="ng-btn ng-btn-primary" onClick={() => setEditing(null)}>
          <span aria-hidden="true" className="text-base leading-none">+</span> Add{" "}
          {term.singular.toLowerCase()}
        </button>
      </div>

      {notice && (
        <div
          role="status"
          className="flex items-center justify-between gap-3 px-4 py-3 rounded-lg bg-[#34D399]/[0.1] text-sm text-[#D1FAE5]"
        >
          {notice}
          <Link href="/bookings" className="text-[#34D399] hover:underline whitespace-nowrap">
            Go to bookings →
          </Link>
        </div>
      )}

      {error && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {error}
        </div>
      )}

      {!loading && !error && list.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">Nothing to rent out yet</div>
          <p className="text-[13px] text-[#8A9791] max-w-[44ch]">
            Add each {term.singular.toLowerCase()} once. Bookings, their invoices and the money
            taken all hang off it.
          </p>
          <button type="button" className="ng-btn ng-btn-primary mt-1" onClick={() => setEditing(null)}>
            Add your first {term.singular.toLowerCase()}
          </button>
        </div>
      )}

      <div className="grid gap-3 sm:gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((f) => {
          const r = earned.get(f.name);
          return (
            <button
              key={f.name}
              type="button"
              onClick={() => openForEdit(f)}
              className="ng-card text-left p-4 sm:p-5 flex flex-col gap-3 hover:bg-[#171F1B] transition-colors"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[16px] text-[#E6EDEA] truncate">{f.facility_name}</div>
                  <div className="text-xs text-[#8A9791] truncate">
                    {[f.kind, f.branch].filter(Boolean).join(" · ") || "—"}
                  </div>
                </div>
                <span className={`ng-tag ${f.is_active ? "ng-tag-on" : ""}`}>
                  {f.is_active ? "Open" : "Closed"}
                </span>
              </div>
              <div className="flex items-end justify-between gap-3">
                <div>
                  <div className="ng-kicker">Per hour</div>
                  <div className="font-mono text-[22px] leading-none mt-1.5 text-[#E6EDEA]">
                    {rs(f.rate_per_hour)}
                  </div>
                </div>
                <div className="text-right text-xs text-[#8A9791]">
                  <div>{hours(f)}</div>
                  <div>{f.slot_minutes === 30 ? "30-minute" : "1-hour"} slots</div>
                </div>
              </div>
              {r && r.bookings > 0 && (
                <div className="pt-3 border-t border-[#232D28] flex items-center justify-between gap-3 text-xs text-[#8A9791]">
                  <span>
                    Last 3 months:{" "}
                    <span className="font-mono text-[#E6EDEA]">{r.bookings}</span> bookings,{" "}
                    <span className="font-mono text-[#E6EDEA]">{Math.round(r.hours)}</span> h
                  </span>
                  <span className="font-mono text-[#34D399]">{rs(r.value)}</span>
                </div>
              )}
            </button>
          );
        })}
      </div>

      {editing !== undefined && (
        <FacilitySheet
          key={editing?.name ?? "new"}
          facility={editing}
          term={term.singular}
          onClose={() => setEditing(undefined)}
          onDone={(message) => {
            setEditing(undefined);
            setNotice(message);
            load();
          }}
        />
      )}
    </div>
  );
}
