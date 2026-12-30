"use client";

// Slot bookings — the daily screen of a turf (or any space rented by the hour).
//
// One sheet per facility per day: every booking once, the free time between
// them cut into slots. Tap a free slot to book it, tap a booking to take the
// balance, move it or cancel it. The invoice and every payment post on the
// server, so the money lands in the books — and in Profit First — as it is taken.

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import Sheet from "@/app/components/Sheet";
import NotReady from "@/app/components/NotReady";
import PersonPick from "@/app/components/PersonPick";
import { extractFrappeError, NOT_READY, toIntlPhone } from "@/lib/frappe";
import {
  buildSheet,
  clock,
  duration,
  longDate,
  openHours,
  shiftDate,
  shortDate,
  toTime,
  todayString,
} from "@/lib/slots";
import type { Person } from "@/lib/parties";
import type {
  BookingChannel,
  BookingChannels,
  BookingDayView,
  BookingQuote,
  BookingRow,
  BookingSource,
  Capabilities,
  FacilityDay,
  GymSettings,
  OutstandingBookings,
} from "@/lib/types";

const PAYMENT_MODES = ["Cash", "UPI", "Card", "Bank Transfer", "Online"];
const SOURCES: BookingSource[] = ["Walk-in", "Phone", "WhatsApp", "Online App", "Regular", "Other"];
const DURATIONS = [30, 60, 90, 120, 150, 180, 240];

function rs(value: number): string {
  const whole = Math.abs(value % 1) < 0.005;
  return `₹${value.toLocaleString("en-IN", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  })}`;
}

/** Every start the desk can pick for a facility, on its own slot grid. */
function startOptions(f: FacilityDay | undefined, include?: number): number[] {
  if (!f) return [];
  const [open, close] = openHours(f);
  const step = f.slot_minutes > 0 ? f.slot_minutes : 60;
  const out: number[] = [];
  for (let t = open; t < close; t += step) out.push(t);
  if (include !== undefined && !out.includes(include)) out.push(include);
  return out.sort((a, b) => a - b);
}

function startLabel(minutes: number): string {
  return minutes >= 1440 ? `${clock(minutes)} (after midnight)` : clock(minutes);
}

async function readError(res: Response): Promise<string> {
  const body = await res.json().catch(() => null);
  return extractFrappeError(body ?? {}) ?? `Something went wrong (${res.status}).`;
}

// ── New booking ─────────────────────────────────────────────────────────────

function NewBookingSheet({
  open,
  facilities,
  date,
  initialFacility,
  initialStart,
  term,
  channels,
  onClose,
  onDone,
}: {
  open: boolean;
  facilities: FacilityDay[];
  date: string;
  initialFacility?: string;
  initialStart?: number;
  term: string;
  /** Booking apps that take the customer's money (Turf Town…). */
  channels: BookingChannel[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [facility, setFacility] = useState(initialFacility ?? facilities[0]?.name ?? "");
  const [bookingDate, setBookingDate] = useState(date);
  const current = facilities.find((f) => f.name === facility);
  const starts = useMemo(() => startOptions(current, initialStart), [current, initialStart]);
  const [start, setStart] = useState<number>(initialStart ?? starts[0] ?? 360);
  const [mins, setMins] = useState<number>(Math.max(60, current?.slot_minutes ?? 60));
  const [name, setName] = useState("");
  // A regular already saved: the booking goes on their own account.
  const [person, setPerson] = useState<Person | null>(null);
  const [phone, setPhone] = useState("");
  const [price, setPrice] = useState("");
  // Once the desk types a price it is theirs; the rate card stops overwriting it.
  const [priceTouched, setPriceTouched] = useState(false);
  const [advance, setAdvance] = useState("");
  const [mode, setMode] = useState("Cash");
  const [source, setSource] = useState<BookingSource>("Walk-in");
  // Set when the booking came through an app: the app holds what was paid there.
  const [channel, setChannel] = useState("");
  const viaApp = channels.find((c) => c.name === channel);
  const [notes, setNotes] = useState("");
  const [quote, setQuote] = useState<BookingQuote | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Ask the rate card (and the clash check) as the slot changes.
  useEffect(() => {
    if (!open || !facility || !bookingDate) return;
    let alive = true;
    const timer = setTimeout(async () => {
      const q = new URLSearchParams({
        facility,
        booking_date: bookingDate,
        start_time: toTime(start),
        duration_mins: String(mins),
      });
      const res = await fetch(`/api/facility-bookings/quote?${q}`);
      if (!alive) return;
      const body = res.ok ? ((await res.json()) as BookingQuote | null) : null;
      setQuote(body && typeof body.amount === "number" ? body : null);
    }, 200);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [open, facility, bookingDate, start, mins]);

  const shownPrice = priceTouched ? price : quote ? String(quote.amount) : price;
  const priceNumber = Number(shownPrice) || 0;
  const advanceNumber = Number(advance) || 0;

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError("Who is the booking for? A name is needed.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/facility-bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          facility,
          booking_date: bookingDate,
          start_time: toTime(start),
          duration_mins: mins,
          customer_name: name.trim(),
          ...(person ? { customer: person.name } : {}),
          // The backend's phone field wants a country code; a bare 10-digit number is Indian.
          phone: phone.trim() ? toIntlPhone(phone) : null,
          amount: priceNumber > 0 ? priceNumber : null,
          advance: advanceNumber,
          payment_mode: mode,
          source: viaApp ? "Online App" : source,
          ...(viaApp ? { channel: viaApp.name } : {}),
          notes: notes.trim() || null,
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(
        advanceNumber > 0
          ? viaApp
            ? `Booked for ${name.trim()} — ${rs(advanceNumber)} paid in ${viaApp.channel_name}.`
            : `Booked for ${name.trim()} — ${rs(advanceNumber)} taken.`
          : `Booked for ${name.trim()}.`
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      title="New booking"
      subtitle={`${current?.facility_name ?? term} · ${shortDate(bookingDate)} · ${clock(start)}–${clock(start + mins)}`}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          onClick={save}
          disabled={busy || !facility || !!quote?.clash}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy
            ? "Booking…"
            : advanceNumber > 0 && !viaApp
            ? `Book and take ${rs(advanceNumber)}`
            : "Book the slot"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        {facilities.length > 1 && (
          <div>
            <label className="ng-label" htmlFor="nb-facility">
              {term}
            </label>
            <select
              id="nb-facility"
              className="ng-input"
              value={facility}
              onChange={(e) => setFacility(e.target.value)}
            >
              {facilities.map((f) => (
                <option key={f.name} value={f.name}>
                  {f.facility_name}
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2 sm:col-span-1">
            <label className="ng-label" htmlFor="nb-date">
              Day
            </label>
            <input
              id="nb-date"
              type="date"
              className="ng-input"
              value={bookingDate}
              onChange={(e) => setBookingDate(e.target.value || date)}
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="nb-start">
              Starts
            </label>
            <select
              id="nb-start"
              className="ng-input"
              value={start}
              onChange={(e) => setStart(Number(e.target.value))}
            >
              {starts.map((t) => (
                <option key={t} value={t}>
                  {startLabel(t)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="ng-label" htmlFor="nb-mins">
              For
            </label>
            <select
              id="nb-mins"
              className="ng-input"
              value={mins}
              onChange={(e) => setMins(Number(e.target.value))}
            >
              {DURATIONS.filter((d) => d >= Math.min(60, current?.slot_minutes ?? 60)).map((d) => (
                <option key={d} value={d}>
                  {duration(d)}
                </option>
              ))}
            </select>
          </div>
        </div>

        {quote?.clash && (
          <p role="alert" className="text-sm text-[#F87171]">
            That time is already taken on {current?.facility_name ?? `this ${term.toLowerCase()}`}.
            Pick another start or a shorter slot.
          </p>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2">
            <PersonPick
              label="Name"
              text={name}
              picked={person}
              phone={phone}
              placeholder="Player or team"
              onType={(v) => {
                setName(v);
                setPerson(null);
              }}
              onPick={(p) => {
                setPerson(p);
                setName(p.customer_name);
                if (p.phone) setPhone(p.phone);
              }}
            />
          </div>
          <div className="col-span-2">
            <label className="ng-label" htmlFor="nb-phone">
              Phone
            </label>
            <input
              id="nb-phone"
              className="ng-input"
              type="tel"
              inputMode="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Optional"
              autoComplete="off"
            />
          </div>
        </div>

        <div>
          <label className="ng-label" htmlFor="nb-source">
            Came through
          </label>
          <select
            id="nb-source"
            className="ng-input"
            value={viaApp ? `app:${viaApp.name}` : source}
            onChange={(e) => {
              const v = e.target.value;
              if (v.startsWith("app:")) {
                setChannel(v.slice(4));
              } else {
                setChannel("");
                setSource(v as BookingSource);
              }
            }}
          >
            {channels.map((c) => (
              <option key={c.name} value={`app:${c.name}`}>
                {c.channel_name} (app)
              </option>
            ))}
            {SOURCES.filter((x) => x !== "Online App" || channels.length === 0).map((x) => (
              <option key={x} value={x}>
                {x}
              </option>
            ))}
          </select>
        </div>

        <div className="rounded-lg bg-[#0F1512] p-3.5 flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="ng-label" htmlFor="nb-price">
                Price{quote?.includes_tax ? " (GST inside)" : ""}
              </label>
              <input
                id="nb-price"
                className="ng-input font-mono"
                inputMode="decimal"
                value={shownPrice}
                onChange={(e) => {
                  setPriceTouched(true);
                  setPrice(e.target.value);
                }}
                placeholder="0"
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="nb-advance">
                {viaApp ? `Paid in ${viaApp.channel_name}` : "Taken now"}
              </label>
              <input
                id="nb-advance"
                className="ng-input font-mono"
                inputMode="decimal"
                value={advance}
                onChange={(e) => setAdvance(e.target.value)}
                placeholder="0"
              />
            </div>
          </div>
          {quote && !priceTouched && quote.breakdown.length > 1 && (
            <p className="text-xs text-[#8A9791]">
              {quote.breakdown
                .map((b) => `${b.minutes} min at ${rs(b.rate_per_hour)}/h`)
                .join(" + ")}
            </p>
          )}
          {priceTouched && quote && Number(price) !== quote.amount && (
            <button
              type="button"
              className="self-start text-xs text-[#34D399] hover:underline"
              onClick={() => setPriceTouched(false)}
            >
              Use the rate card price ({rs(quote.amount)})
            </button>
          )}
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              className="ng-tag hover:text-[#E6EDEA]"
              onClick={() => setAdvance("")}
            >
              Pay later
            </button>
            {priceNumber > 0 && (
              <button
                type="button"
                className="ng-tag ng-tag-on"
                onClick={() => setAdvance(String(priceNumber))}
              >
                Paid in full
              </button>
            )}
          </div>
          {viaApp && (
            <p className="text-xs text-[#8A9791]">
              {viaApp.channel_name} holds this until its next payout. Anything left is collected
              at the gate as usual.
            </p>
          )}
          {advanceNumber > 0 && !viaApp && (
            <div>
              <span className="ng-label">Paid by</span>
              <div className="flex flex-wrap gap-1.5">
                {PAYMENT_MODES.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setMode(m)}
                    aria-pressed={mode === m}
                    className={`px-3 min-h-[36px] rounded-lg text-[13px] border transition-colors ${
                      mode === m
                        ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
                        : "border-[#232D28] text-[#8A9791] hover:text-[#E6EDEA]"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <div>
          <label className="ng-label" htmlFor="nb-notes">
            Note
          </label>
          <input
            id="nb-notes"
            className="ng-input"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional"
          />
        </div>

      </div>
    </Sheet>
  );
}

// ── One booking: collect, move, cancel ──────────────────────────────────────

type Target = {
  booking: BookingRow;
  facility?: FacilityDay;
  facilityName: string;
  date: string;
  /** Opened from the "still owed" list: go straight to taking the money. */
  collectOnly?: boolean;
};

function BookingSheet({
  target,
  canRefund,
  onClose,
  onDone,
}: {
  target: Target;
  canRefund: boolean;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const { booking: b, facility, facilityName, date } = target;
  const [view, setView] = useState<"detail" | "pay" | "move" | "cancel">(
    target.collectOnly ? "pay" : "detail"
  );
  const [amount, setAmount] = useState(String(b.balance));
  const [mode, setMode] = useState("Cash");
  const [moveDate, setMoveDate] = useState(date);
  const startNow = useMemo(() => {
    const [day, time] = (b.starts_at || "").split(/[ T]/);
    if (!day || !time) return undefined;
    const [h, m] = time.split(":").map(Number);
    return (day > date ? 1440 : 0) + h * 60 + (m || 0);
  }, [b.starts_at, date]);
  const starts = useMemo(() => startOptions(facility, startNow), [facility, startNow]);
  const [moveStart, setMoveStart] = useState<number>(startNow ?? starts[0] ?? 360);
  const [refund, setRefund] = useState("0");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(action: string, payload: Record<string, unknown>, done: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/facility-bookings/${encodeURIComponent(b.name)}/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(done);
    } finally {
      setBusy(false);
    }
  }

  const digits = (b.phone ?? "").replace(/\D/g, "");
  const whatsapp = digits.length === 10 ? `91${digits}` : digits;
  const refundNumber = Math.min(Math.max(Number(refund) || 0, 0), b.paid);
  const kept = b.paid - refundNumber;
  const when =
    startNow !== undefined
      ? `${clock(startNow)}–${clock(startNow + b.duration_mins)}`
      : `${b.duration_mins} min`;

  const modeButtons = (
    <div className="flex flex-wrap gap-1.5">
      {PAYMENT_MODES.map((m) => (
        <button
          key={m}
          type="button"
          onClick={() => setMode(m)}
          aria-pressed={mode === m}
          className={`px-3 min-h-[36px] rounded-lg text-[13px] border transition-colors ${
            mode === m
              ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
              : "border-[#232D28] text-[#8A9791] hover:text-[#E6EDEA]"
          }`}
        >
          {m}
        </button>
      ))}
    </div>
  );

  const footer =
    view === "detail" ? (
      <div className="flex flex-col gap-2">
        {b.balance > 0 && (
          <button
            type="button"
            className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
            onClick={() => setView("pay")}
          >
            Collect {rs(b.balance)}
          </button>
        )}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            className="ng-btn ng-btn-secondary"
            onClick={() => setView("move")}
            disabled={!facility}
          >
            Move
          </button>
          <button type="button" className="ng-btn ng-btn-danger" onClick={() => setView("cancel")}>
            Cancel booking
          </button>
        </div>
      </div>
    ) : view === "pay" ? (
      <button
        type="button"
        disabled={busy || !(Number(amount) > 0)}
        className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        onClick={() =>
          act(
            "pay",
            { amount: Number(amount), payment_mode: mode },
            `${rs(Number(amount))} taken from ${b.customer_name}.`
          )
        }
      >
        {busy ? "Saving…" : `Take ${rs(Number(amount) || 0)} by ${mode}`}
      </button>
    ) : view === "move" ? (
      <button
        type="button"
        disabled={busy}
        className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        onClick={() =>
          act(
            "reschedule",
            { booking_date: moveDate, start_time: toTime(moveStart) },
            `Moved to ${shortDate(moveDate)}, ${clock(moveStart)}.`
          )
        }
      >
        {busy ? "Moving…" : `Move to ${shortDate(moveDate)}, ${clock(moveStart)}`}
      </button>
    ) : (
      <button
        type="button"
        disabled={busy}
        className="ng-btn ng-btn-danger w-full !min-h-[48px] text-[15px]"
        onClick={() =>
          act(
            "cancel",
            {
              refund_amount: refundNumber,
              reason: reason.trim() || null,
              ...(refundNumber > 0 ? { payment_mode: mode } : {}),
            },
            refundNumber > 0
              ? `Cancelled — ${rs(refundNumber)} given back.`
              : "Cancelled. The slot is free again."
          )
        }
      >
        {busy
          ? "Cancelling…"
          : refundNumber > 0
          ? `Cancel and give back ${rs(refundNumber)}`
          : "Cancel this booking"}
      </button>
    );

  return (
    <Sheet
      open
      title={b.customer_name}
      subtitle={`${facilityName} · ${shortDate(date)} · ${when}`}
      onClose={onClose}
      error={error}
      footer={footer}
    >
      <div className="flex flex-col gap-4">
        {view !== "detail" && !target.collectOnly && (
          <button
            type="button"
            className="self-start text-[13px] text-[#8A9791] hover:text-[#E6EDEA]"
            onClick={() => {
              setView("detail");
              setError(null);
            }}
          >
            ‹ Back
          </button>
        )}

        {view === "detail" && (
          <>
            <div className="grid grid-cols-3 gap-2">
              {[
                { k: "Price", v: rs(b.grand_total), tone: "text-[#E6EDEA]" },
                { k: "Paid", v: rs(b.paid), tone: "text-[#34D399]" },
                {
                  k: "Balance",
                  v: rs(b.balance),
                  tone: b.balance > 0 ? "text-[#FBBF24]" : "text-[#8A9791]",
                },
              ].map((x) => (
                <div key={x.k} className="rounded-lg bg-[#0F1512] px-3 py-3">
                  <div className="ng-kicker">{x.k}</div>
                  <div className={`font-mono text-lg mt-1 ${x.tone}`}>{x.v}</div>
                </div>
              ))}
            </div>
            {(b.tax ?? 0) > 0 && (
              <p className="text-xs text-[#8A9791]">
                {b.grand_total !== b.amount
                  ? `${rs(b.amount)} plus ${rs(b.tax ?? 0)} GST.`
                  : `Includes ${rs(b.tax ?? 0)} GST.`}
              </p>
            )}
            {(b.phone || b.source || b.channel || b.notes) && (
              <dl className="flex flex-col gap-2 text-sm">
                {b.phone && (
                  <div className="flex items-center justify-between gap-3">
                    <dt className="text-[#8A9791]">Phone</dt>
                    <dd className="flex items-center gap-3">
                      <a href={`tel:${b.phone}`} className="text-[#E6EDEA] hover:text-[#34D399]">
                        {b.phone}
                      </a>
                      {whatsapp && (
                        <a
                          href={`https://wa.me/${whatsapp}`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[#34D399] hover:underline"
                        >
                          WhatsApp
                        </a>
                      )}
                    </dd>
                  </div>
                )}
                {(b.channel || b.source) && (
                  <div className="flex items-center justify-between gap-3">
                    <dt className="text-[#8A9791]">Came through</dt>
                    <dd className="text-[#E6EDEA]">{b.channel || b.source}</dd>
                  </div>
                )}
                {b.notes && (
                  <div className="flex items-start justify-between gap-3">
                    <dt className="text-[#8A9791]">Note</dt>
                    <dd className="text-[#E6EDEA] text-right">{b.notes}</dd>
                  </div>
                )}
              </dl>
            )}
          </>
        )}

        {view === "pay" && (
          <>
            <div>
              <label className="ng-label" htmlFor="bk-amount">
                Amount (balance is {rs(b.balance)})
              </label>
              <input
                id="bk-amount"
                className="ng-input font-mono text-lg"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            <div>
              <span className="ng-label">Paid by</span>
              {modeButtons}
            </div>
          </>
        )}

        {view === "move" && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="ng-label" htmlFor="bk-date">
                Day
              </label>
              <input
                id="bk-date"
                type="date"
                className="ng-input"
                value={moveDate}
                onChange={(e) => setMoveDate(e.target.value || date)}
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="bk-start">
                Starts
              </label>
              <select
                id="bk-start"
                className="ng-input"
                value={moveStart}
                onChange={(e) => setMoveStart(Number(e.target.value))}
              >
                {starts.map((t) => (
                  <option key={t} value={t}>
                    {startLabel(t)}
                  </option>
                ))}
              </select>
            </div>
            <p className="col-span-2 text-xs text-[#8A9791]">
              Same length ({duration(b.duration_mins)}) and same price. Nothing changes in the
              accounts.
            </p>
          </div>
        )}

        {view === "cancel" && (
          <>
            <p className="text-sm text-[#8A9791] leading-relaxed">
              The slot becomes free again.
              {b.balance > 0 ? ` The unpaid ${rs(b.balance)} is no longer owed.` : ""}
              {b.paid > 0
                ? ` ${rs(b.paid)} has been paid — decide below how much of it goes back.`
                : ""}
            </p>
            {b.paid > 0 &&
              (canRefund ? (
                <>
                  <div>
                    <label className="ng-label" htmlFor="bk-refund">
                      Give back (0 keeps the whole {rs(b.paid)})
                    </label>
                    <input
                      id="bk-refund"
                      className="ng-input font-mono"
                      inputMode="decimal"
                      value={refund}
                      onChange={(e) => setRefund(e.target.value)}
                    />
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      <button type="button" className="ng-tag" onClick={() => setRefund("0")}>
                        Keep it all
                      </button>
                      <button
                        type="button"
                        className="ng-tag"
                        onClick={() => setRefund(String(b.paid))}
                      >
                        Give it all back
                      </button>
                    </div>
                  </div>
                  {refundNumber > 0 && (
                    <div>
                      <span className="ng-label">Given back by</span>
                      {modeButtons}
                    </div>
                  )}
                  <p className="text-xs text-[#8A9791]">
                    You keep {rs(kept)} as income
                    {refundNumber > 0 ? `; ${rs(refundNumber)} leaves the till.` : "."}
                  </p>
                </>
              ) : (
                <p className="text-xs text-[#FBBF24]">
                  Only the owner can give money back. Cancelling here keeps the {rs(b.paid)}{" "}
                  already paid.
                </p>
              ))}
            <div>
              <label className="ng-label" htmlFor="bk-reason">
                Why (optional)
              </label>
              <input
                id="bk-reason"
                className="ng-input"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Rain, no-show, customer asked…"
              />
            </div>
          </>
        )}

      </div>
    </Sheet>
  );
}

// ── The day sheet ───────────────────────────────────────────────────────────

export default function BookingsPage() {
  // "Today" is the phone's today, not the server's: the server may sit in another
  // timezone, so the day is only decided once the page is running in the browser.
  const [date, setDate] = useState<string | null>(null);
  const [view, setView] = useState<BookingDayView | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [owed, setOwed] = useState<OutstandingBookings | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [canRefund, setCanRefund] = useState(false);
  const [term, setTerm] = useState({ singular: "Turf", plural: "Turfs" });
  const [notice, setNotice] = useState<string | null>(null);
  const [channels, setChannels] = useState<BookingChannel[]>([]);
  const [adding, setAdding] = useState<{ facility?: string; start?: number } | null>(null);
  const [target, setTarget] = useState<Target | null>(null);

  const load = useCallback(async (day: string) => {
    const res = await fetch(`/api/facility-bookings?date=${day}`);
    if (!res.ok) {
      setLoadError(await readError(res));
      setView(null);
    } else {
      setLoadError(null);
      setView((await res.json()) as BookingDayView | null);
    }
    setLoading(false);
    const owedRes = await fetch("/api/facility-bookings/report?view=outstanding");
    if (owedRes.ok) setOwed((await owedRes.json()) as OutstandingBookings | null);
  }, []);

  useEffect(() => {
    if (!date) return;
    (async () => {
      await load(date);
    })();
  }, [date, load]);

  useEffect(() => {
    (async () => {
      // A customer's page opens the day of the booking it lists.
      const asked = new URLSearchParams(window.location.search).get("date") ?? "";
      setDate((d) => d ?? (/^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : todayString()));
      const [capsRes, settingsRes, channelsRes] = await Promise.all([
        fetch("/api/capabilities"),
        fetch("/api/settings"),
        fetch("/api/booking-channels"),
      ]);
      if (channelsRes.ok) {
        const body = (await channelsRes.json()) as BookingChannels | null;
        setChannels(body && Array.isArray(body.channels) ? body.channels : []);
      }
      if (capsRes.ok) {
        const body = (await capsRes.json()) as { message?: Capabilities };
        setCanRefund(!!body.message?.can_refund);
      }
      if (settingsRes.ok) {
        const body = (await settingsRes.json()) as { data?: GymSettings };
        setTerm({
          singular: body.data?.facility_term_singular || "Turf",
          plural: body.data?.facility_term_plural || "Turfs",
        });
      }
    })();
  }, []);

  const facilities = useMemo(() => view?.facilities ?? [], [view]);

  if (!date) return <div className="min-h-[50vh]" aria-busy="true" />;

  const shown = selected && facilities.some((f) => f.name === selected) ? selected : facilities[0]?.name;
  const today = todayString();
  const isToday = date === today;
  const nowMinutes = new Date().getHours() * 60 + new Date().getMinutes();
  // Balances from other days; today's are already on the sheet.
  const owedElsewhere = (owed?.rows ?? []).filter((r) => r.booking_date !== date);

  if (loadError === NOT_READY) {
    return (
      <NotReady
        what="Bookings"
        purpose="Slot bookings for a turf, court or room: a day sheet, advances and balances, and cancellations."
      />
    );
  }

  const day = date;
  function done(message: string) {
    setAdding(null);
    setTarget(null);
    setNotice(message);
    load(day);
  }

  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      {/* Title and the day being looked at */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Operations</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            Bookings
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5">
            {isToday ? "Today · " : ""}
            {longDate(date)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-lg border border-[#232D28]">
            <button
              type="button"
              aria-label="Previous day"
              onClick={() => {
                setLoading(true);
                setDate(shiftDate(date, -1));
              }}
              className="w-11 h-11 grid place-items-center text-[#8A9791] hover:text-[#E6EDEA]"
            >
              ‹
            </button>
            <input
              type="date"
              aria-label="Day"
              value={date}
              onChange={(e) => {
                if (!e.target.value) return;
                setLoading(true);
                setDate(e.target.value);
              }}
              className="h-11 px-1 bg-transparent text-sm text-[#E6EDEA] border-x border-[#232D28] focus:outline-none [color-scheme:dark]"
            />
            <button
              type="button"
              aria-label="Next day"
              onClick={() => {
                setLoading(true);
                setDate(shiftDate(date, 1));
              }}
              className="w-11 h-11 grid place-items-center text-[#8A9791] hover:text-[#E6EDEA]"
            >
              ›
            </button>
          </div>
          {!isToday && (
            <button
              type="button"
              className="ng-btn ng-btn-secondary !min-h-[44px] text-[13px]"
              onClick={() => {
                setLoading(true);
                setDate(today);
              }}
            >
              Today
            </button>
          )}
          <button
            type="button"
            className="ng-btn ng-btn-primary !min-h-[44px] ml-auto"
            onClick={() => setAdding({ facility: shown })}
            disabled={facilities.length === 0}
          >
            <span aria-hidden="true" className="text-base leading-none">+</span>
            <span className="hidden min-[400px]:inline">New booking</span>
            <span className="min-[400px]:hidden">New</span>
          </button>
        </div>
      </div>

      {notice && (
        <div
          role="status"
          className="flex items-center justify-between gap-3 px-4 py-3 rounded-lg bg-[#34D399]/[0.1] text-sm text-[#D1FAE5]"
        >
          {notice}
          <button
            type="button"
            aria-label="Dismiss"
            className="text-[#8A9791] hover:text-[#E6EDEA]"
            onClick={() => setNotice(null)}
          >
            ×
          </button>
        </div>
      )}

      {loadError && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {loadError}
        </div>
      )}

      {/* The day in four figures */}
      {view && facilities.length > 0 && (
        <section className="ng-hero grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5 p-4 sm:px-[26px] sm:py-[22px]">
          {[
            {
              k: "Booked",
              v: rs(view.totals.value),
              n: `${view.totals.bookings} ${view.totals.bookings === 1 ? "booking" : "bookings"}`,
              tone: "text-[#E6EDEA]",
            },
            { k: "Paid", v: rs(view.totals.collected), n: "so far", tone: "text-[#34D399]" },
            {
              k: "Still to take",
              v: rs(view.totals.balance),
              n: view.totals.balance > 0 ? "collect at the gate" : "nothing owed",
              tone: view.totals.balance > 0 ? "text-[#FBBF24]" : "text-[#8A9791]",
            },
            {
              k: "Hours",
              v: String(Math.round(view.totals.hours * 10) / 10),
              n: `across ${facilities.length} ${
                facilities.length === 1 ? term.singular.toLowerCase() : term.plural.toLowerCase()
              }`,
              tone: "text-[#E6EDEA]",
            },
          ].map((x) => (
            <div key={x.k} className="flex flex-col gap-1.5 min-w-0">
              <div className="ng-kicker">{x.k}</div>
              <div className={`font-mono text-[22px] sm:text-[26px] leading-none ${x.tone}`}>
                {x.v}
              </div>
              <div className="text-xs text-[#8A9791]">{x.n}</div>
            </div>
          ))}
        </section>
      )}

      {/* Nothing to book yet */}
      {!loading && !loadError && facilities.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">
            Add your first {term.singular.toLowerCase()} to start taking bookings
          </div>
          <p className="text-[13px] text-[#8A9791] max-w-[44ch]">
            Give it a name, an hourly price and its opening hours. A rate card for evenings and
            weekends can come later.
          </p>
          <Link href="/facilities" className="ng-btn ng-btn-primary mt-1">
            Set up {term.plural.toLowerCase()}
          </Link>
        </div>
      )}

      {/* Phone: one facility at a time. Wide screens: all of them side by side. */}
      {facilities.length > 1 && (
        <div className="lg:hidden flex gap-1.5 overflow-x-auto ng-noscrollbar -mx-4 px-4">
          {facilities.map((f) => (
            <button
              key={f.name}
              type="button"
              onClick={() => setSelected(f.name)}
              aria-pressed={shown === f.name}
              className={`px-3.5 min-h-[40px] rounded-lg text-sm whitespace-nowrap border transition-colors ${
                shown === f.name
                  ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
                  : "border-[#232D28] text-[#8A9791]"
              }`}
            >
              {f.facility_name}
              <span className="font-mono ml-2 text-xs opacity-80">
                {f.bookings.filter((b) => b.status !== "Cancelled").length}
              </span>
            </button>
          ))}
        </div>
      )}

      <div
        className={`grid gap-4 ${
          facilities.length >= 3 ? "lg:grid-cols-3" : facilities.length === 2 ? "lg:grid-cols-2" : ""
        } ${loading ? "opacity-60" : ""}`}
      >
        {facilities.map((f) => {
          const rows = buildSheet(f, date);
          const cancelled = f.bookings.filter((b) => b.status === "Cancelled");
          return (
            <section
              key={f.name}
              className={`ng-card overflow-hidden ${shown === f.name ? "" : "hidden lg:block"}`}
            >
              <div className="flex items-baseline gap-3 px-4 py-3.5 border-b border-[#232D28]">
                <h2 className="text-[15px] font-medium text-[#E6EDEA] truncate">
                  {f.facility_name}
                </h2>
                {f.kind && <span className="text-xs text-[#8A9791] truncate">{f.kind}</span>}
                <span className="font-mono text-xs text-[#8A9791] ml-auto whitespace-nowrap">
                  {rs(f.rate_per_hour)}/h
                </span>
              </div>
              <ul>
                {rows.map((row) =>
                  row.kind === "booking" ? (
                    <li key={row.booking.name} className="border-b border-[#E6EDEA]/[0.05]">
                      <button
                        type="button"
                        onClick={() =>
                          setTarget({
                            booking: row.booking,
                            facility: f,
                            facilityName: f.facility_name,
                            date,
                          })
                        }
                        className="w-full flex items-stretch gap-3 pl-0 pr-4 text-left hover:bg-[#E6EDEA]/[0.04] transition-colors"
                        style={{
                          // A two-hour booking reads as taller than a one-hour one.
                          minHeight: `${Math.min(132, 56 + ((row.end - row.start) / 30 - 2) * 12)}px`,
                        }}
                      >
                        <span className="w-[3px] bg-[#34D399] rounded-r" aria-hidden="true" />
                        <span className="font-mono text-[13px] text-[#E6EDEA] w-[92px] flex-none py-3 leading-snug">
                          {clock(row.start)}
                          <span className="block text-[11px] text-[#8A9791]">
                            to {clock(row.end)}
                          </span>
                        </span>
                        <span className="min-w-0 flex-1 py-3">
                          <span className="block text-[15px] text-[#E6EDEA] truncate">
                            {row.booking.customer_name}
                          </span>
                          <span className="block text-xs text-[#8A9791] truncate">
                            {[duration(row.end - row.start), row.booking.channel || row.booking.source]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </span>
                        <span className="py-3 flex flex-col items-end gap-1">
                          {row.booking.balance > 0 ? (
                            <span className="ng-tag ng-tag-warn font-mono">
                              {rs(row.booking.balance)} due
                            </span>
                          ) : (
                            <span className="ng-tag ng-tag-on">Paid</span>
                          )}
                          <span className="font-mono text-xs text-[#8A9791]">
                            {rs(row.booking.grand_total)}
                          </span>
                        </span>
                      </button>
                    </li>
                  ) : (
                    <li key={`free-${row.start}`} className="border-b border-[#E6EDEA]/[0.05]">
                      <button
                        type="button"
                        onClick={() => setAdding({ facility: f.name, start: row.start })}
                        className="group w-full flex items-center gap-3 px-4 min-h-[48px] text-left hover:bg-[#34D399]/[0.06] transition-colors"
                      >
                        <span
                          className={`font-mono text-[13px] w-[80px] flex-none ${
                            isToday && row.end <= nowMinutes ? "text-[#5B6763]" : "text-[#8A9791]"
                          }`}
                        >
                          {clock(row.start)}
                        </span>
                        <span
                          className={`text-[13px] flex-1 ${
                            isToday && row.end <= nowMinutes ? "text-[#5B6763]" : "text-[#8A9791]"
                          }`}
                        >
                          {isToday && row.end <= nowMinutes ? "Went unbooked" : "Free"}
                        </span>
                        <span className="text-[13px] text-[#34D399] opacity-70 group-hover:opacity-100">
                          + Book
                        </span>
                      </button>
                    </li>
                  )
                )}
              </ul>
              {cancelled.length > 0 && (
                <div className="px-4 py-3 text-xs text-[#8A9791]">
                  Cancelled today: {cancelled.map((c) => c.customer_name).join(", ")}
                </div>
              )}
            </section>
          );
        })}
      </div>

      {/* Money still owed on bookings from other days */}
      {owedElsewhere.length > 0 && (
        <section className="ng-card overflow-hidden">
          <div className="flex items-baseline gap-3 px-4 py-3.5 border-b border-[#232D28]">
            <h2 className="text-[15px] font-medium text-[#E6EDEA]">Still owed from other days</h2>
            <span className="font-mono text-sm text-[#FBBF24] ml-auto">
              {rs(owedElsewhere.reduce((s, r) => s + r.balance, 0))}
            </span>
          </div>
          <ul>
            {owedElsewhere.slice(0, 12).map((r) => (
              <li
                key={r.name}
                className="flex items-center gap-3 px-4 py-3 border-b border-[#E6EDEA]/[0.05] last:border-b-0"
              >
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-[#E6EDEA] truncate">{r.customer_name}</div>
                  <div className="text-xs text-[#8A9791] truncate">
                    {r.facility_name} · {shortDate(r.booking_date)}
                    {r.days_overdue > 0
                      ? ` · ${r.days_overdue} ${r.days_overdue === 1 ? "day" : "days"} ago`
                      : ""}
                  </div>
                </div>
                <span className="font-mono text-sm text-[#E6EDEA]">{rs(r.balance)}</span>
                <button
                  type="button"
                  className="ng-btn ng-btn-secondary !min-h-[36px] text-[13px]"
                  onClick={() =>
                    setTarget({
                      booking: {
                        name: r.name,
                        start_time: r.start_time,
                        end_time: r.start_time,
                        starts_at: "",
                        ends_at: "",
                        duration_mins: 0,
                        customer_name: r.customer_name,
                        phone: r.phone,
                        amount: r.grand_total,
                        grand_total: r.grand_total,
                        paid: r.paid,
                        balance: r.balance,
                        status: "Booked",
                      },
                      facilityName: r.facility_name,
                      date: r.booking_date,
                      collectOnly: true,
                    })
                  }
                >
                  Collect
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {adding && (
        <NewBookingSheet
          key={`${adding.facility}-${adding.start}-${date}`}
          open
          facilities={facilities}
          date={date}
          initialFacility={adding.facility}
          initialStart={adding.start}
          term={term.singular}
          channels={channels}
          onClose={() => setAdding(null)}
          onDone={done}
        />
      )}

      {target && (
        <BookingSheet
          key={target.booking.name}
          target={target}
          canRefund={canRefund}
          onClose={() => setTarget(null)}
          onDone={done}
        />
      )}
    </div>
  );
}
