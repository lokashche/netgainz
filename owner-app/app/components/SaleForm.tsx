"use client";

// A sale, as a bill now or an order for later: pick the goods, then who it is for
// and how it is paid. Two steps on a phone, side by side on a wide screen.

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import NewItemSheet from "@/app/components/NewItemSheet";
import PartySheet, { PartyNote } from "@/app/components/PartySheet";
import PayModes from "@/app/components/PayModes";
import PayReference from "@/app/components/PayReference";
import PickField from "@/app/components/PickField";
import Sheet from "@/app/components/Sheet";
import { Choices, FullScreen, Loading, Mark, NumInput, Problem, SearchBox, Sum } from "@/app/components/kit";
import { call, discountLabel, matches, newTap, photoUrl, rs, sums, type Goods, type GoodsList, type Order } from "@/lib/orders";
import type { BillOptions, NewLine } from "@/lib/bills";
import { todayString } from "@/lib/slots";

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

/** The same discount as a choice on this form. */
function discountOf(order?: Order): { by: Off | null; amount: string } {
  if (!order || !(order.discount > 0)) return { by: null, amount: "" };
  const items = order.items.reduce((s, i) => s + i.amount, 0);
  const by = ([5, 10] as const).find((pct) => paise((items * pct) / 100) === order.discount);
  return by ? { by, amount: "" } : { by: "other", amount: String(order.discount) };
}

/** ``correct`` is an invoice with a mistake on it: the form opens filled in, and saving
 *  replaces that invoice. */
export default function SaleForm({ later = false, correct }: { later?: boolean; correct?: Order }) {
  const router = useRouter();
  const [goods, setGoods] = useState<Goods[] | null>(null);
  const [owner, setOwner] = useState(false);
  const [options, setOptions] = useState<BillOptions>({
    gst_rates: [],
    customers: [],
    new_item: { gst_rate: 18, gst_hsn_code: "" },
  });
  const [step, setStep] = useState<1 | 2>(1);
  const [lines, setLines] = useState<NewLine[]>(() =>
    (correct?.items ?? []).map((i) => ({ goods: i.goods_item, label: i.goods_item, qty: i.qty, price: String(i.rate), gst: 0 }))
  );
  const [find, setFind] = useState("");
  const [customer, setCustomer] = useState(correct && correct.customer_name !== WALK_IN_NAME ? correct.customer_name : "");
  const [needed, setNeeded] = useState(todayString);
  const [offBy, setOffBy] = useState<Off | null>(() => discountOf(correct).by);
  const [discount, setDiscount] = useState(() => discountOf(correct).amount);
  const [reason, setReason] = useState("");
  const [surplus, setSurplus] = useState<"back" | "keep">("back");
  const [pay, setPay] = useState<Pay | null>(null);
  const [part, setPart] = useState("");
  const [mode, setMode] = useState<string | null>(null);
  const [reference, setReference] = useState("");
  const [spend, setSpend] = useState(true);
  const [sheet, setSheet] = useState<"item" | "leave" | "customer" | null>(null);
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

  const close = useCallback(() => setSheet(null), []);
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
  // Credit from goods they returned pays first.
  const held = correct ? correct.paid : later ? 0 : (known?.credit ?? 0);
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

  const typed = shorthand(find);
  // Not packing and the like, and what has run out goes last.
  const shown = (goods ?? [])
    .filter((g) => (g.track_stock || g.sell_price > 0) && (!typed.find || matches(g.goods_name, typed.find)))
    .sort((a, b) => Number(!!a.track_stock && a.free <= 0) - Number(!!b.track_stock && b.free <= 0));
  const left = (name: string) => {
    const g = goods?.find((x) => x.name === name);
    // What is on the invoice being corrected comes back first.
    const back = correct?.items.find((i) => i.goods_item === name)?.qty ?? 0;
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
    if (later && !name) return setError("Select a customer for this order.");
    if (!later) {
      if (!pay && due > 0) return setError("Select a payment option.");
      if (pay === "part" && !(now > 0)) return setError("Enter the amount received.");
      if (due > 0 && pay !== "full" && !name) return setError("Select a customer. A walk-in sale must be paid in full.");
    }
    if (now > due + 0.005 && (later || pay === "part")) return setError(`The amount cannot be more than the balance due of ${rs(due)}.`);
    if (correct && !reason.trim()) return setError("Enter the reason for the correction.");
    const takesMoney = later ? now > 0 : refunds || (due > 0 && pay !== "later");
    if (takesMoney && !mode) return setError("Select a payment mode.");

    setBusy(true);
    clear();
    const body = {
      customer_name: known?.customer_name ?? (name || "Walk-in Customer"),
      phone: known?.mobile_no || null,
      items: sold.map((l) => ({ goods_item: l.goods, qty: l.qty, rate: Number(l.price) })),
      discount: off,
      payment_mode: mode ?? "Cash",
      reference: mode === "Cash" ? "" : reference,
      request_id: tap,
    };
    const res = correct
      ? await call<Order>("/api/bills/correct", {
          ...body,
          order: correct.name,
          reason,
          money: refunds ? "back" : "keep",
          paid: pay === "part" ? now : 0,
          paid_in_full: pay === "full" && due > 0 ? 1 : 0,
        })
      : later
      ? await call<Order>("/api/orders/create", { ...body, promised_on: needed, advance: now })
      : await call<Order>("/api/bills/create", {
          ...body,
          paid: pay === "part" ? now : 0,
          paid_in_full: pay === "full" && due > 0 ? 1 : 0,
          use_credit: credit > 0 ? 1 : 0,
        });
    if (res.data) return router.replace(`/bills/${encodeURIComponent(res.data.name)}`);
    setBusy(false);
    setError(res.error);
  }

  const home = correct ? `/bills/${encodeURIComponent(correct.name)}` : later ? "/orders" : "/bills";
  function back() {
    if (step === 2) {
      clear();
      setStep(1);
    } else if (sold.length && !correct) setSheet("leave");
    else router.push(home);
  }

  const money = (
    <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
      {busy ? "Saving…" : `${correct ? "Save corrected invoice" : later ? "Save order" : "Create invoice"} · ${rs(total)}`}
    </button>
  );

  return (
    <FullScreen
      title={correct ? `Correct ${correct.bill_no}` : later ? "New order" : "New invoice"}
      back={step === 2 ? "Back to items" : "Close"}
      onBack={back}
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
                              {none ? " · Out of stock" : over ? ` · only ${free} available` : ` · ${free} available`}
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
            <PickField
              label="Customer"
              noun="customer"
              value={customer}
              onChange={(v) => {
                setCustomer(v);
                clear();
              }}
              choices={options.customers
                .filter((c) => !WALK_IN.test(c.customer_name))
                .map((c) => ({
                  label: c.customer_name,
                  sub: [c.mobile_no, c.gstin && `GSTIN ${c.gstin}`].filter(Boolean).join(" · "),
                  also: `${c.mobile_no ?? ""} ${c.gstin ?? ""}`,
                  last: c.last,
                }))}
              placeholder={later ? "Select customer" : "Walk-in"}
              search="Name, phone or GSTIN"
              none={later ? undefined : { label: "Walk-in", sub: "Customer name not recorded" }}
            />
            <PartyNote kind="customer" known={known} typed={customer} onOpen={() => setSheet("customer")} />
            {later && (
              <label>
                <span className="ng-label">Delivery date</span>
                <input type="date" className="ng-input ng-fig" min={todayString()} value={needed} onChange={(e) => setNeeded(e.target.value)} />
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
      {sheet === "customer" && (
        <PartySheet
          kind="customer"
          name={known?.name}
          typed={customer.trim()}
          onClose={close}
          onDone={(savedAs) => {
            setSheet(null);
            setCustomer(savedAs);
            void load();
          }}
        />
      )}
      {sheet === "leave" && (
        <Sheet
          open
          title={later ? "Discard this order?" : "Discard this invoice?"}
          subtitle="Your entries have not been saved."
          onClose={close}
          footer={
            <div className="grid grid-cols-2 gap-3">
              <button type="button" className="ng-btn ng-btn-secondary" onClick={() => router.push(home)}>
                Discard
              </button>
              <button type="button" className="ng-btn ng-btn-primary" onClick={close}>
                Continue editing
              </button>
            </div>
          }
        >
          {null}
        </Sheet>
      )}
    </FullScreen>
  );
}
