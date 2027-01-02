"use client";

// A sale, as an invoice now, an order for later or an estimate to agree on: pick the
// goods, then who it is for and how it is paid. Two steps on a phone, side by side on a
// wide screen. Left half way, it is kept as a draft.

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import DeliveryField from "@/app/components/DeliveryField";
import NewItemSheet from "@/app/components/NewItemSheet";
import PartySheet, { PartyNote } from "@/app/components/PartySheet";
import PayModes from "@/app/components/PayModes";
import PayReference from "@/app/components/PayReference";
import PickField from "@/app/components/PickField";
import Sheet from "@/app/components/Sheet";
import { Choices, FullScreen, Loading, Mark, NumInput, Problem, SearchBox, Sum } from "@/app/components/kit";
import { call, discountLabel, matches, newTap, photoUrl, rs, sums, type Goods, type GoodsList, type Order } from "@/lib/orders";
import type { BillOptions, NewLine } from "@/lib/bills";
import type { Place } from "@/lib/parties";
import { draftSettled, keepDraft, type DraftBody, type Estimate, type SaleKind } from "@/lib/estimates";
import { shiftDate, todayString } from "@/lib/slots";

const PAY = [
  { key: "full", label: "Full payment" },
  { key: "part", label: "Part payment" },
  { key: "later", label: "Pay later" },
] as const;
/** A round total, a percent of the items, or a sum typed in. */
type Off = "round" | 5 | 10 | "other";
type Pay = (typeof PAY)[number]["key"];

/** "LN04 2x1500", the way it is written on a pad: two of them at 1,500. */
function shorthand(text: string) {
  const m = text.trim().match(/^(.+?)\s+(\d+)\s*[x×*]\s*([\d,]+(?:\.\d+)?)$/i);
  return m
    ? { find: m[1], qty: Number(m[2]), price: m[3].replace(/,/g, "") }
    : { find: text.trim(), qty: 0, price: "" };
}

/** The records every sale without a name shares; "Walk-in" is offered in their place. */
const WALK_IN = /^walk-in/i;
const WALK_IN_NAME = "Walk-in Customer";

const paise = (n: number) => Math.round(n * 100) / 100;

/** How long an estimate holds unless another date is entered. */
const VALID_DAYS = 15;

const NAMES = {
  Invoice: { title: "New invoice", save: "Create invoice", home: "/bills" },
  Order: { title: "New order", save: "Save order", home: "/orders" },
  Estimate: { title: "New estimate", save: "Save estimate", home: "/estimates" },
};

/** The same discount as a choice on this form. */
function discountOf(order?: Order | Estimate): { by: Off | null; amount: string } {
  if (order && "discount_by" in order && order.discount_by) {
    const by = ([5, 10, "round", "other"] as const).find((k) => String(k) === order.discount_by) ?? "other";
    return { by, amount: by === "other" ? String(order.discount || "") : "" };
  }
  if (!order || !(order.discount > 0)) return { by: null, amount: "" };
  const items = order.items.reduce((s, i) => s + i.amount, 0);
  const by = ([5, 10] as const).find((pct) => paise((items * pct) / 100) === order.discount);
  return by ? { by, amount: "" } : { by: "other", amount: String(order.discount) };
}

/** The form opens filled in with one of these:
 *  - ``correct``: an invoice with a mistake on it, which saving replaces;
 *  - ``revise``: an order not delivered yet, or an estimate, which saving changes;
 *  - ``from``: a draft, or the estimate this sale is made from. */
export default function SaleForm({
  kind = "Invoice",
  correct,
  revise,
  from,
}: {
  kind?: SaleKind;
  correct?: Order;
  revise?: Order | Estimate;
  from?: Estimate;
}) {
  const router = useRouter();
  const later = kind === "Order";
  const quote = kind === "Estimate";
  const start = correct ?? revise ?? from;
  // What this sale already holds is not in the stock left, and comes back to it.
  const holding = correct ?? (later ? revise : undefined);
  const changed = correct ?? revise;
  const advance = revise && "paid" in revise ? revise.paid : 0;
  const [goods, setGoods] = useState<Goods[] | null>(null);
  const [owner, setOwner] = useState(false);
  const [options, setOptions] = useState<BillOptions>({
    gst_rates: [],
    address_from: null,
    customers: [],
    new_item: { gst_rate: 18, gst_hsn_code: "" },
  });
  const [step, setStep] = useState<1 | 2>(1);
  const [lines, setLines] = useState<NewLine[]>(() =>
    (start?.items ?? []).map((i) => ({ goods: i.goods_item, label: i.goods_item, qty: i.qty, price: String(i.rate), gst: 0 }))
  );
  const [find, setFind] = useState("");
  const [customer, setCustomer] = useState(start && start.customer_name !== WALK_IN_NAME ? start.customer_name : "");
  const [place, setPlace] = useState<Place | null>(() => {
    const to = start?.delivery;
    return to ? { line: to.line, city: to.city, pincode: to.pincode } : null;
  });
  const [needed, setNeeded] = useState(() => start?.promised_on || todayString());
  const [until, setUntil] = useState(
    () => (start && "valid_until" in start ? start.valid_until : null) || shiftDate(todayString(), VALID_DAYS)
  );
  const [offBy, setOffBy] = useState<Off | null>(() => discountOf(start).by);
  const [discount, setDiscount] = useState(() => discountOf(start).amount);
  const [reason, setReason] = useState("");
  const [surplus, setSurplus] = useState<"back" | "keep">("back");
  const [pay, setPay] = useState<Pay | null>(null);
  const [part, setPart] = useState("");
  const [mode, setMode] = useState<string | null>(null);
  const [reference, setReference] = useState("");
  const [spend, setSpend] = useState(true);
  const [sheet, setSheet] = useState<"item" | "leave" | "customer" | null>(null);
  /** What was typed when a customer who is not in the list is added. */
  const [adding, setAdding] = useState<string | null>(null);
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [stock, opts] = await Promise.all([call<GoodsList>("/api/goods"), call<BillOptions>("/api/bills/options")]);
    if (stock.data) {
      setGoods(stock.data.goods);
      setOwner(stock.data.is_owner);
    } else setError(stock.error);
    if (opts.data) setOptions(opts.data);
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);

  const close = useCallback(() => {
    setSheet(null);
    setAdding(null);
  }, []);
  const known = options.customers.find((c) => c.customer_name.toLowerCase() === customer.trim().toLowerCase());
  const sold = lines.filter((l) => l.qty > 0);
  // The rate is the item's own; an invoice being corrected does not carry it.
  const priced = sold.map((l) => ({ ...l, price: Number(l.price) || 0, gst: goods?.find((g) => g.name === l.goods)?.gst_rate ?? l.gst }));
  const pieces = sold.reduce((n, l) => n + l.qty, 0);

  // Worked out again whenever the items change. Rounding is whatever brings the total,
  // GST and all, down to a round hundred.
  const { items, total: plainTotal } = sums(priced, 0);
  const round = Math.floor((plainTotal + 0.005) / 100) * 100;
  const roundOff = plainTotal > 0 ? paise(items - round / (plainTotal / items)) : 0;
  const canRound = roundOff > 0 && round > 0;
  const off =
    offBy === "round"
      ? canRound
        ? roundOff
        : 0
      : offBy === "other"
        ? Number(discount) || 0
        : paise((items * (offBy ?? 0)) / 100);
  const { taxable, gst: tax, total } = sums(priced, off);
  // On a large GST invoice the buyer's address is required by law, whoever they are.
  const unaddressed = !quote && !!options.address_from && paise(taxable) >= options.address_from && !known?.addressed;
  const rule = `on an invoice of ${rs(options.address_from ?? 0)} or more before GST`;
  // Credit from goods they returned pays first.
  const held = correct ? correct.paid : kind !== "Invoice" ? 0 : (known?.credit ?? 0);
  const credit = spend || correct ? Math.min(held, paise(total)) : 0;
  const due = paise(total - credit);
  // Paid on the old invoice and more than the corrected one comes to.
  const extra = correct ? paise(Math.max(0, correct.paid - total)) : 0;
  const refunds = extra > 0 && (surplus === "back" || !customer.trim());
  const offers: [Off, string][] = [
    ...(canRound ? ([["round", `Round to ${rs(round)}`]] as [Off, string][]) : []),
    [5, "5%"],
    [10, "10%"],
    ["other", "Other"],
  ];

  // ── The draft: a new sale left before it is saved ──
  const resumed = from?.status === "Draft";
  const [draftId] = useState(() => (from && resumed ? from.name : newTap()));
  const entered = JSON.stringify([sold.map((l) => [l.goods, l.qty, Number(l.price) || 0]), customer.trim(), offBy, discount, needed, until, place]);
  const [opened] = useState(entered);
  const touched = entered !== opened;
  const drafts = !changed;
  const draft: DraftBody = {
    draft: draftId,
    kind,
    items: priced.map((l) => ({ goods_item: l.goods, qty: l.qty, rate: l.price })),
    customer_name: customer.trim(),
    discount: off,
    discount_by: offBy === null ? null : String(offBy),
    promised_on: later ? needed : null,
    valid_until: quote ? until : null,
    delivery: quote ? null : place,
    estimate: (resumed ? from?.source_estimate : from?.name) ?? null,
  };
  const latest = useRef<{ body: DraftBody; entered: string } | null>(null);
  useEffect(() => {
    latest.current = drafts && sold.length ? { body: draft, entered } : null;
  });
  const kept = useRef({ entered: opened, onServer: resumed });
  /** Saved or thrown away: leaving must not bring the draft back. */
  const finished = useRef(false);

  const keep = useCallback(async (): Promise<string | null> => {
    const now = latest.current;
    if (!now) return null;
    const res = await keepDraft(now.body);
    if (res.error !== undefined) return res.error;
    kept.current = { entered: now.entered, onServer: true };
    return null;
  }, []);
  // The back button, another app, a closed tab: what was entered is kept.
  useEffect(() => {
    const leaving = () => {
      if (!finished.current && latest.current && latest.current.entered !== kept.current.entered) void keep();
    };
    const hidden = () => document.visibilityState === "hidden" && leaving();
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("pagehide", leaving);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("pagehide", leaving);
      leaving();
    };
  }, [keep]);

  const typed = shorthand(find);
  // Not packing and the like, and what has run out goes last.
  const shown = (goods ?? [])
    .filter((g) => (g.track_stock || g.sell_price > 0) && (!typed.find || matches(g.goods_name, typed.find)))
    .sort((a, b) => Number(!!a.track_stock && a.free <= 0) - Number(!!b.track_stock && b.free <= 0));
  const left = (name: string) => {
    // An estimate holds nothing, so it may be for more than is in stock.
    if (quote) return Infinity;
    const g = goods?.find((x) => x.name === name);
    const back = (holding?.items ?? []).reduce((n, i) => n + (i.goods_item === name ? i.qty : 0), 0);
    return g?.track_stock ? g.free + back : Infinity;
  };

  function clear() {
    setError(null);
  }
  function put(g: Pick<Goods, "name" | "goods_name" | "sell_price" | "gst_rate">) {
    clear();
    const { qty, price } = typed;
    const usual = g.sell_price ? String(g.sell_price) : "";
    setLines((now) =>
      now.some((l) => l.goods === g.name)
        ? now.map((l) =>
            l.goods === g.name ? { ...l, qty: qty || l.qty + 1, price: price || l.price } : l
          )
        : [...now, { goods: g.name, label: g.goods_name, qty: qty || 1, price: price || usual, gst: g.gst_rate }]
    );
    if (qty) setFind("");
  }
  function change(name: string, next: Partial<NewLine>) {
    clear();
    setLines((now) => now.map((l) => (l.goods === name ? { ...l, ...next } : l)));
  }
  const less = (l: NewLine) =>
    l.qty <= 1 ? setLines((now) => now.filter((x) => x.goods !== l.goods)) : change(l.goods, { qty: l.qty - 1 });

  /** What is wrong with the items, if anything. */
  function itemsProblem(): string | null {
    if (!sold.length) return "Add at least one item.";
    const over = sold.find((l) => l.qty > left(l.goods));
    if (over) return `${over.label}: only ${Math.max(0, left(over.goods))} available.`;
    return null;
  }
  function next() {
    const wrong = itemsProblem();
    if (wrong) return setError(wrong);
    clear();
    setStep(2);
  }

  async function save() {
    const wrong = itemsProblem();
    if (wrong) return setError(wrong);
    const unpriced = sold.find((l) => !(Number(l.price) > 0));
    if (unpriced) return setError(`Enter a price for ${unpriced.label}.`);
    if (off > items) return setError("The discount must be less than the subtotal.");
    const now = Number(part) || 0;
    const name = customer.trim();
    if (kind !== "Invoice" && !name) return setError(`Select a customer for this ${kind.toLowerCase()}.`);
    if (unaddressed) return setError(name ? `Add the address of ${name}. It is required ${rule}.` : `Select a customer with an address. It is required ${rule}.`);
    const to = name && !quote ? place : null;
    if (to && !(to.line.trim() && to.city.trim() && to.pincode.trim())) return setError("Enter the delivery address, city and PIN code.");
    if (kind === "Invoice") {
      if (!pay && due > 0) return setError("Select a payment option.");
      if (pay === "part" && !(now > 0)) return setError("Enter the amount received.");
      if (due > 0 && pay !== "full" && !name) return setError("Select a customer. A walk-in sale must be paid in full.");
    }
    if (later && revise && advance > paise(total) + 0.005)
      return setError(`The advance received is ${rs(advance)}. The new total cannot be less than that.`);
    if (now > due + 0.005 && (later || pay === "part")) return setError(`The amount cannot be more than the balance due of ${rs(due)}.`);
    if (correct && !reason.trim()) return setError("Enter the reason for the correction.");
    const takesMoney = quote ? false : later ? now > 0 : refunds || (due > 0 && pay !== "later");
    if (takesMoney && !mode) return setError("Select a payment mode.");

    setBusy(true);
    clear();
    finished.current = true;
    await draftSettled();
    const body = {
      customer_name: known?.customer_name ?? (name || "Walk-in Customer"),
      phone: known?.mobile_no || null,
      items: sold.map((l) => ({ goods_item: l.goods, qty: l.qty, rate: Number(l.price) })),
      discount: off,
      request_id: tap,
    };
    const paying = { payment_mode: mode ?? "Cash", reference: mode === "Cash" ? "" : reference };
    const source = kept.current.onServer ? draftId : (from?.name ?? null);
    if (quote) {
      const res = await call<Estimate>("/api/estimates/save", {
        ...body,
        valid_until: until || null,
        estimate: revise?.name ?? null,
        source: kept.current.onServer ? draftId : null,
      });
      if (res.data) return router.replace(`/estimates/${encodeURIComponent(res.data.name)}`);
      finished.current = false;
      setBusy(false);
      return setError(res.error);
    }
    // Empty is the customer's own address, also when it was another one before.
    const delivery = to ?? {};
    const res = revise
      ? await call<Order>("/api/orders/change", { order: revise.name, items: body.items, discount: off, promised_on: needed, delivery })
      : correct
      ? await call<Order>("/api/bills/correct", {
          ...body,
          delivery,
          ...paying,
          order: correct.name,
          reason,
          money: refunds ? "back" : "keep",
          paid: pay === "part" ? now : 0,
          paid_in_full: pay === "full" && due > 0 ? 1 : 0,
        })
      : later
      ? await call<Order>("/api/orders/create", { ...body, ...paying, delivery, promised_on: needed, advance: now, source })
      : await call<Order>("/api/bills/create", {
          ...body,
          delivery,
          ...paying,
          paid: pay === "part" ? now : 0,
          paid_in_full: pay === "full" && due > 0 ? 1 : 0,
          use_credit: credit > 0 ? 1 : 0,
          source,
        });
    if (res.data) return router.replace(`/bills/${encodeURIComponent(res.data.name)}`);
    finished.current = false;
    setBusy(false);
    setError(res.error);
  }

  const words = NAMES[kind];
  const home = changed
    ? `/${quote ? "estimates" : "bills"}/${encodeURIComponent(changed.name)}`
    : from?.number
      ? `/estimates/${encodeURIComponent(from.name)}`
      : words.home;
  const leaveFor = (href: string) => {
    finished.current = true;
    router.push(href);
  };
  async function saveDraft() {
    setBusy(true);
    clear();
    const wrong = await keep();
    setBusy(false);
    if (wrong === null) return leaveFor(words.home);
    setSheet(null);
    setError(wrong);
  }
  async function discard() {
    finished.current = true;
    await draftSettled();
    if (kept.current.onServer) {
      const res = await call("/api/estimates/discard", { draft: draftId });
      if (res.error !== undefined) {
        finished.current = false;
        setSheet(null);
        return setError(res.error);
      }
    }
    router.push(home);
  }
  function back() {
    if (step === 2) {
      clear();
      setStep(1);
    } else if (touched && (sold.length || changed)) setSheet("leave");
    else leaveFor(home);
  }

  const money = (
    <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
      {busy ? "Saving…" : `${correct ? "Save corrected invoice" : words.save} · ${rs(total)}`}
    </button>
  );

  return (
    <FullScreen
      title={
        correct ? `Correct ${correct.bill_no}` : revise ? ("number" in revise ? `Edit ${revise.number}` : "Edit order") : words.title
      }
      back={step === 2 ? "Back to items" : "Close"}
      onBack={back}
      right={
        drafts &&
        sold.length > 0 && (
          <button type="button" disabled={busy} onClick={saveDraft} className="ng-btn ng-btn-secondary mr-2 shrink-0">
            Save draft
          </button>
        )
      }
      footer={
        <div className="flex flex-col gap-3 lg:max-w-[420px] lg:ml-auto">
          <Problem>{error}</Problem>
          {step === 1 && (
            <div className="flex items-center gap-4 lg:hidden">
              <div className="flex-1 min-w-0">
                <div className="ng-fig text-xl text-[#E6EDEA] leading-tight">{rs(items)}</div>
                <div className="text-sm text-[#9CAAA4]">
                  {pieces ? `Qty ${pieces}, before GST` : "No items added"}
                </div>
              </div>
              <button type="button" onClick={next} disabled={!sold.length} className="ng-btn ng-btn-primary !min-h-[52px] !px-8 !text-base">
                Next
              </button>
            </div>
          )}
          <div className={step === 1 ? "hidden lg:block" : ""}>{money}</div>
        </div>
      }
    >
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_420px] items-start">
        {/* ── What is being sold ── */}
        <section className={`flex-col gap-4 min-w-0 ${step === 1 ? "flex" : "hidden lg:flex"}`} aria-label="Items">
          {resumed && (
            <div className="flex items-center justify-between gap-3 rounded-lg bg-[#1F2A25] px-3.5 py-2 text-[15px] text-[#C9D5CF]">
              This is a saved draft.
              <button type="button" onClick={discard} className="text-[#34D399] min-h-[44px] px-2">
                Discard draft
              </button>
            </div>
          )}
          {from?.number && (
            <p className="rounded-lg bg-[#1F2A25] px-3.5 py-3 text-[15px] text-[#C9D5CF]">
              From estimate {from.number}. Change anything the customer has revised.
            </p>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const first = shown.find((g) => left(g.name) > 0);
              if (typed.find && first) put(first);
            }}
          >
            <SearchBox value={find} onChange={setFind} label="Item name or code (e.g. LN04 2x1500)" />
          </form>
          {!goods && !error && <Loading />}
          {goods && (
            <div className="ng-card divide-y divide-[#29352F] overflow-hidden">
              {shown.map((g) => {
                const line = lines.find((l) => l.goods === g.name);
                const free = left(g.name);
                const none = free <= 0;
                const stock = quote ? g.free : free;
                const over = !!line && line.qty > free;
                return (
                  <div key={g.name} className={`flex items-center pr-3 ${line ? "bg-[#34D399]/[0.07]" : ""}`}>
                    <button
                      type="button"
                      disabled={none || (!!line && !typed.qty && line.qty >= free)}
                      onClick={() => put(g)}
                      className="flex-1 min-w-0 flex items-center gap-3 pl-4 pr-2 py-3 min-h-[72px] text-left disabled:cursor-default"
                    >
                      <span className={none ? "opacity-40" : ""}>
                        <Mark name={g.goods_name} size={56} photo={photoUrl(g.name, g.photo)} />
                      </span>
                      <span className="min-w-0">
                        <span className={`block text-base leading-snug ${none ? "text-[#9CAAA4]" : "text-[#E6EDEA]"}`}>
                          {g.goods_name}
                        </span>
                        <span className="block text-sm text-[#9CAAA4]">
                          <span className="ng-fig">
                            {typed.qty ? `${typed.qty} × ${rs(Number(typed.price))}` : g.sell_price ? rs(g.sell_price) : "Price not set"}
                          </span>
                          {g.track_stock ? (
                            <span className={over ? "text-[#FCA5A5]" : ""}>
                              {stock <= 0 ? " · Out of stock" : over ? ` · only ${free} available` : ` · ${stock} available`}
                            </span>
                          ) : null}
                        </span>
                      </span>
                    </button>
                    {line ? (
                      <div className="flex items-center rounded-xl border border-[#4A5851] shrink-0">
                        <button type="button" aria-label={`Decrease quantity of ${g.goods_name}`} className="w-11 h-11 text-xl text-[#C9D5CF]" onClick={() => less(line)}>
                          −
                        </button>
                        <input
                          aria-label={`Quantity of ${g.goods_name}`}
                          className="w-9 h-11 !bg-transparent text-center ng-fig text-base text-[#E6EDEA] focus:outline-none"
                          inputMode="numeric"
                          value={line.qty || ""}
                          onChange={(e) => change(g.name, { qty: Number(e.target.value.replace(/\D/g, "")) || 0 })}
                        />
                        <button
                          type="button"
                          aria-label={`Increase quantity of ${g.goods_name}`}
                          disabled={line.qty >= free}
                          className="w-11 h-11 text-xl text-[#34D399] disabled:opacity-30"
                          onClick={() => change(g.name, { qty: line.qty + 1 })}
                        >
                          +
                        </button>
                      </div>
                    ) : (
                      !none && (
                        <button
                          type="button"
                          onClick={() => put(g)}
                          className="shrink-0 min-h-[44px] px-4 rounded-xl text-[15px] text-[#34D399] bg-[#34D399]/[0.1]"
                        >
                          Add
                        </button>
                      )
                    )}
                  </div>
                );
              })}
              {!shown.length && <p className="px-4 py-6 text-[15px] text-[#9CAAA4]">No items match “{typed.find}”.</p>}
              {owner && (
                <button
                  type="button"
                  onClick={() => setSheet("item")}
                  className="w-full px-4 min-h-[60px] text-left text-[15px] text-[#34D399]"
                >
                  + Add service or other item
                </button>
              )}
            </div>
          )}
        </section>

        {/* ── Who it is for, and the money ── */}
        <section className={`flex-col gap-6 min-w-0 ${step === 2 ? "flex" : "hidden lg:flex"}`} aria-label="Customer and payment">
          <div className="flex flex-col gap-4" onChange={clear}>
            {later && revise ? (
              <div>
                <span className="ng-label">Customer</span>
                <p className="text-base text-[#E6EDEA]">{customer}</p>
              </div>
            ) : (
              <PickField
                label="Customer"
                noun="customer"
                value={customer}
                onChange={(v) => {
                  setCustomer(v);
                  clear();
                }}
                onAdd={setAdding}
                choices={options.customers
                  .filter((c) => !WALK_IN.test(c.customer_name))
                  .map((c) => ({
                    label: c.customer_name,
                    sub: [c.mobile_no, c.gstin && `GSTIN ${c.gstin}`].filter(Boolean).join(" · "),
                    also: `${c.mobile_no ?? ""} ${c.gstin ?? ""}`,
                    last: c.last,
                  }))}
                placeholder={kind === "Invoice" ? "Walk-in" : "Select customer"}
                search="Name, phone or GSTIN"
                none={kind === "Invoice" ? { label: "Walk-in", sub: "Customer name not recorded" } : undefined}
              />
            )}
            <PartyNote
              kind="customer"
              known={known}
              typed={customer}
              needs={unaddressed ? `Address required ${rule}` : undefined}
              onOpen={() => setSheet("customer")}
            />
            {!quote && !!customer.trim() && (
              <DeliveryField
                value={place}
                addressed={!!known?.addressed}
                onChange={(to) => {
                  setPlace(to);
                  clear();
                }}
              />
            )}
            {later && (
              <label>
                <span className="ng-label">Delivery date</span>
                <input type="date" className="ng-input ng-fig" min={todayString()} value={needed} onChange={(e) => setNeeded(e.target.value)} />
              </label>
            )}
            {quote && (
              <label>
                <span className="ng-label">Valid until</span>
                <input type="date" className="ng-input ng-fig" min={todayString()} value={until} onChange={(e) => setUntil(e.target.value)} />
              </label>
            )}
          </div>

          <div className="ng-card p-4 flex flex-col gap-4">
            {!sold.length && <p className="text-[15px] text-[#9CAAA4]">No items added.</p>}
            {sold.map((l) => (
              <div key={l.goods} className="flex items-center gap-3">
                <span className="flex-1 min-w-0">
                  <span className="block text-[15px] text-[#E6EDEA] leading-snug">{l.label}</span>
                  <span className="block ng-fig text-sm text-[#9CAAA4]">
                    {l.qty} × {rs(Number(l.price) || 0)} = {rs(l.qty * (Number(l.price) || 0))}
                  </span>
                </span>
                <NumInput
                  aria-label={`Selling price of ${l.label}, before GST`}
                  className="!w-28 text-right"
                  value={l.price}
                  onChange={(v) => change(l.goods, { price: v })}
                />
              </div>
            ))}
            {sold.length > 0 && (
              <dl className="flex flex-col gap-2.5 border-t border-[#29352F] pt-4">
                <Sum label="Subtotal" value={rs(items)} />
                <div className="flex flex-col gap-2 py-1">
                  <Sum label={discountLabel(off, items)} value={off > 0 ? rs(-off) : "None"} />
                  <div className="flex flex-wrap gap-2" role="group" aria-label="Discount">
                    {offers.map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        aria-pressed={offBy === key}
                        onClick={() => {
                          setOffBy(offBy === key ? null : key);
                          clear();
                        }}
                        className={`px-3.5 min-h-[44px] rounded-full text-[15px] border ${
                          offBy === key
                            ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.1] font-medium"
                            : "border-[#4A5851] text-[#C9D5CF]"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {offBy === "other" && (
                    <NumInput
                      aria-label="Discount amount (₹)"
                      placeholder="Discount amount (₹)"
                      value={discount}
                      onChange={(v) => {
                        setDiscount(v);
                        clear();
                      }}
                    />
                  )}
                </div>
                {off > 0 && <Sum label="Taxable value" value={rs(taxable)} />}
                <Sum label="GST" value={rs(tax)} />
                <Sum label="Total" value={rs(total)} strong />
              </dl>
            )}
          </div>

          {later && revise && advance > 0 && (
            <dl className="ng-card p-4 flex flex-col gap-2.5">
              <Sum label="Advance received" value={rs(advance)} />
              <Sum label="Balance due" value={rs(Math.max(0, paise(total - advance)))} strong />
            </dl>
          )}

          {!quote && !(later && revise) && (
            <div className="flex flex-col gap-4">
              {later ? (
                <label>
                  <span className="ng-label">Advance received (optional)</span>
                  <NumInput
                    value={part}
                    placeholder="0"
                    onChange={(v) => {
                      setPart(v);
                      clear();
                    }}
                  />
                </label>
              ) : (
                <>
                  {correct && (
                    <label>
                      <span className="ng-label">Reason for the correction</span>
                      <input
                        className="ng-input"
                        value={reason}
                        maxLength={500}
                        placeholder="e.g. Wrong price entered"
                        onChange={(e) => {
                          setReason(e.target.value);
                          clear();
                        }}
                      />
                      <span className="block mt-1.5 text-sm text-[#9CAAA4]">
                        {`Invoice ${correct.bill_no} is cancelled with a credit note, and a new invoice with today's date replaces it.`}
                      </span>
                    </label>
                  )}
                  {correct && correct.paid > 0 && (
                    <dl className="ng-card p-4 flex flex-col gap-2.5">
                      <Sum label={`Paid on ${correct.bill_no}`} value={rs(correct.paid)} />
                      {extra > 0 ? <Sum label="Refundable to customer" value={rs(extra)} strong /> : <Sum label="Balance due" value={rs(due)} strong />}
                    </dl>
                  )}
                  {extra > 0 && !!customer.trim() && (
                    <Choices
                      label="Refund option"
                      items={[
                        { key: "back", label: "Refund now" },
                        { key: "keep", label: "Keep as credit" },
                      ]}
                      on={surplus}
                      onPick={(k) => {
                        setSurplus(k);
                        clear();
                      }}
                    />
                  )}
                  {!correct && held > 0 && (
                    <label className="flex items-center gap-3 min-h-[48px] text-[15px] text-[#E6EDEA]">
                      <input
                        type="checkbox"
                        className="w-5 h-5 accent-[#34D399]"
                        checked={spend}
                        onChange={(e) => {
                          setSpend(e.target.checked);
                          clear();
                        }}
                      />
                      <span>
                        Apply credit balance of {rs(held)}
                        {credit > 0 && <span className="block text-sm text-[#9CAAA4]">{due > 0 ? `${rs(due)} balance due` : "No balance due"}</span>}
                      </span>
                    </label>
                  )}
                  {due > 0 && <div>
                    <span className="ng-label">Payment</span>
                    <Choices
                      items={PAY}
                      on={pay}
                      label="Payment"
                      onPick={(k) => {
                        setPay(k);
                        clear();
                      }}
                    />
                  </div>}
                  {due > 0 && pay === "part" && (
                    <label>
                      <span className="ng-label">Amount received</span>
                      <NumInput
                        value={part}
                        onChange={(v) => {
                          setPart(v);
                          clear();
                        }}
                      />
                      {Number(part) > 0 && Number(part) < due && (
                        <span className="block mt-1.5 text-sm text-[#FBBF24]">{rs(due - Number(part))} balance due</span>
                      )}
                    </label>
                  )}
                </>
              )}
              {(later ? Number(part) > 0 : refunds || due > 0 && (pay === "full" || pay === "part")) && (
                <>
                  <PayModes
                    mode={mode}
                    onChange={(m) => {
                      setMode(m);
                      clear();
                    }}
                  />
                  <PayReference mode={mode} value={reference} onChange={setReference} />
                </>
              )}
            </div>
          )}
        </section>
      </div>

      {sheet === "item" && (
        <NewItemSheet
          rates={options.gst_rates}
          usualRate={options.new_item.gst_rate}
          onClose={close}
          onDone={(item) => {
            setSheet(null);
            setFind("");
            put(item);
            void load();
          }}
        />
      )}
      {(sheet === "customer" || adding !== null) && (
        <PartySheet
          kind="customer"
          name={adding === null ? known?.name : undefined}
          typed={adding ?? customer.trim()}
          onClose={close}
          onDone={(savedAs) => {
            close();
            clear();
            setCustomer(savedAs);
            void load();
          }}
        />
      )}
      {sheet === "leave" && (
        <Sheet
          open
          title={drafts ? "Save as a draft?" : "Discard your changes?"}
          subtitle={drafts ? `You can finish it later from ${kind}s.` : "They have not been saved."}
          onClose={close}
          footer={
            <div className="grid grid-cols-2 gap-3">
              <button type="button" disabled={busy} className="ng-btn ng-btn-secondary" onClick={discard}>
                Discard
              </button>
              <button type="button" disabled={busy} className="ng-btn ng-btn-primary" onClick={drafts ? saveDraft : close}>
                {drafts ? "Save draft" : "Continue editing"}
              </button>
            </div>
          }
        >
          {drafts && (
            <button type="button" className="text-[15px] text-[#34D399] min-h-[44px]" onClick={close}>
              Continue editing
            </button>
          )}
        </Sheet>
      )}
    </FullScreen>
  );
}
