"use client";

// Booking apps — Turf Town, Playo and the like.
//
// A customer who books in an app pays the app, not the business. The app holds
// the money and pays it out later, less its cut. Two things follow, and this
// screen is both: knowing how much each app is holding right now, and recording
// a payout when it lands — what reached the bank, and what they kept. Their cut
// is filed as a pass-through cost, so the Profit First split is worked out on
// the money that is actually the business's.

import { useCallback, useEffect, useState } from "react";
import Sheet from "@/app/components/Sheet";
import NotReady from "@/app/components/NotReady";
import { extractFrappeError, NOT_READY } from "@/lib/frappe";
import { shortDate, todayString } from "@/lib/slots";
import type {
  BookingChannel,
  BookingChannels,
  Capabilities,
  ChannelStatement,
} from "@/lib/types";

function rs(value: number): string {
  const whole = Math.abs(value % 1) < 0.005;
  return `₹${value.toLocaleString("en-IN", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  })}`;
}

async function readError(res: Response): Promise<string> {
  const body = await res.json().catch(() => null);
  return extractFrappeError(body ?? {}) ?? `Something went wrong (${res.status}).`;
}

// ── Add or edit an app ──────────────────────────────────────────────────────

function ChannelSheet({
  channel,
  onClose,
  onDone,
}: {
  channel: BookingChannel | null;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [name, setName] = useState(channel?.channel_name ?? "");
  const [percent, setPercent] = useState(
    channel?.commission_percent ? String(channel.commission_percent) : ""
  );
  const [active, setActive] = useState(channel ? channel.is_active === 1 : true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError("Which app is it? A name is needed.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/booking-channels", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(channel ? { name: channel.name } : {}),
          channel_name: name.trim(),
          commission_percent: Number(percent) || 0,
          is_active: active ? 1 : 0,
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(channel ? `${name.trim()} saved.` : `${name.trim()} added.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title={channel ? channel.channel_name : "Add a booking app"}
      subtitle={channel ? undefined : "Any app that takes the customer's money for you."}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : channel ? "Save" : "Add app"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <div>
          <label className="ng-label" htmlFor="ch-name">
            App
          </label>
          <input
            id="ch-name"
            className="ng-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Turf Town"
            autoComplete="off"
            disabled={!!channel}
          />
        </div>
        <div>
          <label className="ng-label" htmlFor="ch-pct">
            Their usual cut (%)
          </label>
          <input
            id="ch-pct"
            className="ng-input font-mono"
            inputMode="decimal"
            value={percent}
            onChange={(e) => setPercent(e.target.value)}
            placeholder="0"
          />
          <p className="text-xs text-[#8A9791] mt-1.5">
            Only used to suggest the fee when you record a payout. The payout itself is always
            the real figures from their statement.
          </p>
        </div>
        {channel && (
          <label className="flex items-center justify-between gap-3 min-h-[44px] cursor-pointer">
            <span className="text-sm text-[#E6EDEA]">Still taking bookings through it</span>
            <input
              type="checkbox"
              checked={active}
              onChange={(e) => setActive(e.target.checked)}
              className="w-5 h-5 accent-[#34D399]"
            />
          </label>
        )}
      </div>
    </Sheet>
  );
}

// ── Record a payout ─────────────────────────────────────────────────────────

function PayoutSheet({
  channel,
  onClose,
  onDone,
}: {
  channel: BookingChannel;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [received, setReceived] = useState("");
  const [fees, setFees] = useState("");
  // Until the owner types a fee, suggest one from the app's usual cut.
  const [feesTouched, setFeesTouched] = useState(false);
  const [date, setDate] = useState(todayString());
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const receivedNumber = Number(received) || 0;
  const pct = channel.commission_percent || 0;
  // They paid out (100 - pct)% of the bookings; the fee is the other pct%.
  const suggested =
    pct > 0 && pct < 100 && receivedNumber > 0
      ? Math.round(((receivedNumber * pct) / (100 - pct)) * 100) / 100
      : 0;
  const shownFees = feesTouched ? fees : suggested ? String(suggested) : "";
  const feesNumber = Number(shownFees) || 0;
  const gross = Math.round((receivedNumber + feesNumber) * 100) / 100;
  const over = gross > channel.held + 0.005;

  async function save() {
    setError(null);
    setBusy(true);
    try {
      const res = await fetch(`/api/booking-channels/${encodeURIComponent(channel.name)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          received: receivedNumber,
          fees: feesNumber,
          payout_date: date,
          reference: reference.trim() || null,
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(`${rs(receivedNumber)} from ${channel.channel_name} recorded in the bank.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title={`Payout from ${channel.channel_name}`}
      subtitle={`They are holding ${rs(channel.held)} of your money`}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy || receivedNumber <= 0 || over}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Recording…" : `Record ${rs(receivedNumber)} received`}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="po-received">
              Reached your bank
            </label>
            <input
              id="po-received"
              className="ng-input font-mono text-lg"
              inputMode="decimal"
              value={received}
              onChange={(e) => setReceived(e.target.value)}
              placeholder="0"
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="po-fees">
              They kept
            </label>
            <input
              id="po-fees"
              className="ng-input font-mono text-lg"
              inputMode="decimal"
              value={shownFees}
              onChange={(e) => {
                setFeesTouched(true);
                setFees(e.target.value);
              }}
              placeholder="0"
            />
          </div>
        </div>
        <p className="text-xs text-[#8A9791] -mt-1">
          &ldquo;They kept&rdquo; is everything deducted on their statement: commission, fees and
          the GST on them.
          {suggested > 0 && !feesTouched ? ` Suggested from their usual ${pct}% cut.` : ""}
        </p>

        <div className="rounded-lg bg-[#0F1512] px-3.5 py-3 flex items-center justify-between gap-3">
          <span className="text-[13px] text-[#8A9791]">This settles</span>
          <span className={`font-mono text-base ${over ? "text-[#F87171]" : "text-[#E6EDEA]"}`}>
            {rs(gross)} <span className="text-[#8A9791] text-xs">of {rs(channel.held)}</span>
          </span>
        </div>
        {over && (
          <p role="alert" className="text-sm text-[#F87171]">
            That is more than {channel.channel_name} is holding in your books. A booking paid in
            the app has probably not been entered yet — add it first, then record the payout.
          </p>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="po-date">
              Date it landed
            </label>
            <input
              id="po-date"
              type="date"
              className="ng-input [color-scheme:dark]"
              value={date}
              onChange={(e) => setDate(e.target.value || todayString())}
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="po-ref">
              Reference
            </label>
            <input
              id="po-ref"
              className="ng-input"
              value={reference}
              onChange={(e) => setReference(e.target.value)}
              placeholder="UTR, optional"
              autoComplete="off"
            />
          </div>
        </div>

      </div>
    </Sheet>
  );
}

// ── The screen ──────────────────────────────────────────────────────────────

export default function PayoutsPage() {
  const [data, setData] = useState<BookingChannels | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isOwner, setIsOwner] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  // undefined = closed, null = adding, a channel = editing it.
  const [editing, setEditing] = useState<BookingChannel | null | undefined>(undefined);
  const [paying, setPaying] = useState<BookingChannel | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [statement, setStatement] = useState<ChannelStatement | null>(null);

  const load = useCallback(async () => {
    const res = await fetch("/api/booking-channels?all=1");
    if (!res.ok) {
      setError(await readError(res));
    } else {
      setError(null);
      const body = (await res.json()) as BookingChannels | null;
      setData(body && Array.isArray(body.channels) ? body : { channels: [], held_total: 0 });
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    (async () => {
      await load();
      const res = await fetch("/api/capabilities");
      if (!res.ok) return;
      const body = (await res.json()) as { message?: Capabilities };
      setIsOwner(!!body.message?.can_manage_finance);
    })();
  }, [load]);

  async function toggle(channel: BookingChannel) {
    if (open === channel.name) {
      setOpen(null);
      return;
    }
    setOpen(channel.name);
    setStatement(null);
    const res = await fetch(`/api/booking-channels/${encodeURIComponent(channel.name)}`);
    if (res.ok) setStatement((await res.json()) as ChannelStatement | null);
  }

  function done(message: string) {
    setEditing(undefined);
    setPaying(null);
    setOpen(null);
    setNotice(message);
    load();
  }

  // A login limited to one branch is not told what an app holds (it is company-wide);
  // the figure arrives empty, and is shown as nothing rather than breaking the screen.
  const channels = (data?.channels ?? []).map((c) => ({ ...c, held: Number(c.held) || 0 }));

  if (error === NOT_READY) {
    return (
      <NotReady
        what="App payouts"
        purpose="Money customers pay through a booking app such as Turf Town, tracked until the app pays you."
      />
    );
  }


  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Cashflow</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            App payouts
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5 max-w-[56ch]">
            Money customers paid through a booking app, and when it reached your bank.
          </p>
        </div>
        {isOwner && (
          <button type="button" className="ng-btn ng-btn-secondary" onClick={() => setEditing(null)}>
            <span aria-hidden="true" className="text-base leading-none">+</span> Add an app
          </button>
        )}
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

      {error && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {error}
        </div>
      )}

      {channels.length > 0 && (
        <section className="ng-hero flex flex-col gap-2 p-5 sm:px-[26px] sm:py-[22px]">
          <div className="ng-kicker !text-[#34D399]">Held by apps</div>
          <div className="font-mono text-[36px] sm:text-[44px] leading-none text-[#E6EDEA]">
            {rs(data?.held_total ?? 0)}
          </div>
          <div className="text-sm text-[#8A9791]">
            {(data?.held_total ?? 0) > 0
              ? "Paid by customers, not in your bank yet. It is already counted as income."
              : "Nothing waiting. Every app payment has reached your bank."}
          </div>
        </section>
      )}

      {!loading && !error && channels.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">No booking apps set up</div>
          <p className="text-[13px] text-[#8A9791] max-w-[46ch]">
            If customers book and pay through an app such as Turf Town, add it here. Bookings
            marked as paid in the app are then tracked until the app pays you.
          </p>
          {isOwner && (
            <button type="button" className="ng-btn ng-btn-primary mt-1" onClick={() => setEditing(null)}>
              Add a booking app
            </button>
          )}
        </div>
      )}

      <div className="flex flex-col gap-3">
        {channels.map((c) => (
          <section key={c.name} className="ng-card overflow-hidden">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4 sm:p-5">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <h2 className="text-[16px] text-[#E6EDEA] truncate">{c.channel_name}</h2>
                  {!c.is_active && <span className="ng-tag">Not in use</span>}
                </div>
                <div className="text-xs text-[#8A9791] mt-0.5">
                  {c.commission_percent ? `Usually keeps ${c.commission_percent}%` : "Cut not set"}
                  {c.last_payout_on ? ` · last paid out ${shortDate(c.last_payout_on)}` : ""}
                </div>
              </div>
              <div className="text-right">
                <div className="ng-kicker">Holding</div>
                <div
                  className={`font-mono text-[22px] leading-none mt-1.5 ${
                    c.held > 0 ? "text-[#FBBF24]" : "text-[#8A9791]"
                  }`}
                >
                  {rs(c.held)}
                </div>
              </div>
              <div className="flex gap-2 w-full sm:w-auto">
                {isOwner && (
                  <button
                    type="button"
                    className="ng-btn ng-btn-primary flex-1 sm:flex-none"
                    disabled={c.held <= 0}
                    onClick={() => setPaying(c)}
                  >
                    Record payout
                  </button>
                )}
                <button
                  type="button"
                  className="ng-btn ng-btn-secondary flex-1 sm:flex-none"
                  aria-expanded={open === c.name}
                  onClick={() => toggle(c)}
                >
                  {open === c.name ? "Hide" : "Activity"}
                </button>
                {isOwner && (
                  <button type="button" className="ng-btn ng-btn-ghost" onClick={() => setEditing(c)}>
                    Edit
                  </button>
                )}
              </div>
            </div>

            {open === c.name && (
              <div className="border-t border-[#232D28]">
                {!statement ? (
                  <div className="px-5 py-6 text-sm text-[#8A9791]">Loading…</div>
                ) : statement.payments.length === 0 && statement.payouts.length === 0 ? (
                  <div className="px-5 py-6 text-sm text-[#8A9791]">
                    Nothing yet. Take a booking and mark it as paid in {c.channel_name}.
                  </div>
                ) : (
                  <div className="grid md:grid-cols-2 md:divide-x divide-[#232D28]">
                    <div>
                      <div className="ng-kicker px-4 sm:px-5 pt-4 pb-2">Paid in the app</div>
                      <ul>
                        {statement.payments.slice(0, 15).map((p) => (
                          <li
                            key={p.payment_entry}
                            className="flex items-center gap-3 px-4 sm:px-5 py-2.5 border-t border-[#E6EDEA]/[0.05]"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="text-sm text-[#E6EDEA] truncate">
                                {p.customer_name || p.booking || "Payment"}
                              </div>
                              <div className="text-xs text-[#8A9791] truncate">
                                {[
                                  p.facility_name,
                                  p.booking_date ? `plays ${shortDate(p.booking_date)}` : null,
                                  `paid ${shortDate(p.posting_date)}`,
                                ]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </div>
                            </div>
                            <span
                              className={`font-mono text-sm ${
                                p.kind === "refund" ? "text-[#F87171]" : "text-[#E6EDEA]"
                              }`}
                            >
                              {p.kind === "refund" ? "−" : ""}
                              {rs(Math.abs(p.amount))}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <div className="ng-kicker px-4 sm:px-5 pt-4 pb-2">Payouts</div>
                      {statement.payouts.length === 0 ? (
                        <div className="px-4 sm:px-5 pb-4 text-sm text-[#8A9791]">
                          No payout recorded yet.
                        </div>
                      ) : (
                        <ul>
                          {statement.payouts.slice(0, 15).map((p) => (
                            <li
                              key={p.name}
                              className="flex items-center gap-3 px-4 sm:px-5 py-2.5 border-t border-[#E6EDEA]/[0.05]"
                            >
                              <div className="min-w-0 flex-1">
                                <div className="text-sm text-[#E6EDEA]">
                                  {shortDate(p.payout_date)}
                                </div>
                                <div className="text-xs text-[#8A9791] truncate">
                                  settled {rs(p.gross)} · they kept {rs(p.fees)}
                                  {p.reference ? ` · ${p.reference}` : ""}
                                </div>
                              </div>
                              <span className="font-mono text-sm text-[#34D399]">
                                {rs(p.received)}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        ))}
      </div>

      {editing !== undefined && (
        <ChannelSheet
          key={editing?.name ?? "new"}
          channel={editing}
          onClose={() => setEditing(undefined)}
          onDone={done}
        />
      )}
      {paying && (
        <PayoutSheet key={paying.name} channel={paying} onClose={() => setPaying(null)} onDone={done} />
      )}
    </div>
  );
}
