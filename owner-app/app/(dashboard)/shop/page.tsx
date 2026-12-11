"use client";

// The Shop — drinks, snacks, supplements.
//
// Three jobs, one screen:
//   * a counter sale: tap what was taken, take the money;
//   * stock in: what was bought, how many, what it cost;
//   * a count: for a fridge or vending machine nobody stands at — count what is
//     left, say what money came out of it, and the sale is worked out for you.
//
// A sale is never refused because the shelf "should" be empty. People sell what
// is in front of them; the count puts the numbers right afterwards.

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import Sheet from "@/app/components/Sheet";
import NotReady from "@/app/components/NotReady";
import { extractFrappeError, NOT_READY } from "@/lib/frappe";
import { useDeskBranch } from "@/lib/useBranches";
import type {
  CheckinSearchRow,
  ShopCountResult,
  ShopCountSheet,
  ShopProduct,
  ShopProducts,
  ShopSaleResult,
  ShopToday,
} from "@/lib/types";

const PAYMENT_MODES = ["Cash", "UPI", "Card", "Bank Transfer", "Online"];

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

function ModeButtons({ mode, onChange }: { mode: string; onChange: (m: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {PAYMENT_MODES.map((m) => (
        <button
          key={m}
          type="button"
          onClick={() => onChange(m)}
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
}

function Stepper({
  qty,
  onChange,
  label,
}: {
  qty: number;
  onChange: (q: number) => void;
  label: string;
}) {
  return (
    <div className="flex items-center rounded-lg border border-[#232D28]">
      <button
        type="button"
        aria-label={`One less ${label}`}
        onClick={() => onChange(Math.max(0, qty - 1))}
        className="w-10 h-10 grid place-items-center text-lg text-[#8A9791] hover:text-[#E6EDEA]"
      >
        −
      </button>
      <span className="font-mono text-sm w-7 text-center text-[#E6EDEA]">{qty}</span>
      <button
        type="button"
        aria-label={`One more ${label}`}
        onClick={() => onChange(qty + 1)}
        className="w-10 h-10 grid place-items-center text-lg text-[#34D399]"
      >
        +
      </button>
    </div>
  );
}

// ── Take payment for the basket ─────────────────────────────────────────────

function PaySheet({
  lines,
  setQty,
  branch,
  onClose,
  onDone,
}: {
  lines: { product: ShopProduct; qty: number }[];
  setQty: (name: string, qty: number) => void;
  branch: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [mode, setMode] = useState("Cash");
  // A gym can put the sale on a member's own account; anyone else is a walk-in.
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<CheckinSearchRow[]>([]);
  const [member, setMember] = useState<CheckinSearchRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const total = lines.reduce((s, l) => s + l.qty * l.product.sell_price, 0);
  const units = lines.reduce((s, l) => s + l.qty, 0);

  useEffect(() => {
    if (member || query.trim().length < 2) return;
    let alive = true;
    const timer = setTimeout(async () => {
      const res = await fetch(`/api/check-in/members?q=${encodeURIComponent(query.trim())}`);
      if (!alive || !res.ok) return;
      setHits(((await res.json()) as CheckinSearchRow[]).slice(0, 5));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query, member]);

  async function pay() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/shop/sell", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: lines.map((l) => ({ product: l.product.name, qty: l.qty })),
          payment_mode: mode,
          ...(member ? { member: member.name } : {}),
          ...(branch ? { branch_name: branch } : {}),
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      const body = (await res.json()) as ShopSaleResult;
      const warn = body.warnings?.length ? ` ${body.warnings.join(" ")}` : "";
      onDone(`${rs(body.total ?? total)} taken by ${mode}.${warn}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title="Take payment"
      subtitle={`${units} ${units === 1 ? "item" : "items"}`}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy || units === 0}
          onClick={pay}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : `Take ${rs(total)} by ${mode}`}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <ul className="flex flex-col">
          {lines.map((l) => (
            <li
              key={l.product.name}
              className="flex items-center gap-3 py-2 border-b border-[#E6EDEA]/[0.05] last:border-b-0"
            >
              <div className="min-w-0 flex-1">
                <div className="text-sm text-[#E6EDEA] truncate">{l.product.product_name}</div>
                <div className="font-mono text-xs text-[#8A9791]">
                  {rs(l.product.sell_price)} each
                </div>
              </div>
              <Stepper
                qty={l.qty}
                label={l.product.product_name}
                onChange={(q) => setQty(l.product.name, q)}
              />
              <span className="font-mono text-sm text-[#E6EDEA] w-[68px] text-right">
                {rs(l.qty * l.product.sell_price)}
              </span>
            </li>
          ))}
        </ul>

        <div>
          <span className="ng-label">Paid by</span>
          <ModeButtons mode={mode} onChange={setMode} />
        </div>

        <div>
          <label className="ng-label" htmlFor="sh-member">
            On a member&apos;s account (optional)
          </label>
          {member ? (
            <div className="flex items-center justify-between gap-3 rounded-lg bg-[#0F1512] px-3 min-h-[44px]">
              <span className="text-sm text-[#E6EDEA] truncate">
                {member.full_name}
                <span className="font-mono text-xs text-[#8A9791] ml-2">
                  {member.member_code || member.name}
                </span>
              </span>
              <button
                type="button"
                className="text-[13px] text-[#8A9791] hover:text-[#E6EDEA]"
                onClick={() => {
                  setMember(null);
                  setQuery("");
                  setHits([]);
                }}
              >
                Remove
              </button>
            </div>
          ) : (
            <>
              <input
                id="sh-member"
                className="ng-input"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Name, code or phone — leave empty for a walk-in"
                autoComplete="off"
              />
              {hits.length > 0 && query.trim().length >= 2 && (
                <ul className="mt-1.5 rounded-lg border border-[#232D28] overflow-hidden">
                  {hits.map((h) => (
                    <li key={h.name}>
                      <button
                        type="button"
                        onClick={() => setMember(h)}
                        className="w-full flex items-center justify-between gap-3 px-3 min-h-[44px] text-left hover:bg-[#E6EDEA]/[0.05]"
                      >
                        <span className="text-sm text-[#E6EDEA] truncate">{h.full_name}</span>
                        <span className="font-mono text-xs text-[#8A9791]">
                          {h.member_code || h.name}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>

      </div>
    </Sheet>
  );
}

// ── Stock in ────────────────────────────────────────────────────────────────

type StockLine = { product: string; qty: string; cost: string };

function StockInSheet({
  products,
  branch,
  onClose,
  onDone,
}: {
  products: ShopProduct[];
  branch: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const first = products[0];
  const [lines, setLines] = useState<StockLine[]>([
    { product: first?.name ?? "", qty: "", cost: first?.cost_price ? String(first.cost_price) : "" },
  ]);
  const [supplier, setSupplier] = useState("");
  const [mode, setMode] = useState("Cash");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function patch(i: number, change: Partial<StockLine>) {
    setLines((rows) => rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  }

  const clean = lines.filter((l) => l.product && Number(l.qty) > 0);
  const total = clean.reduce((s, l) => s + Number(l.qty) * (Number(l.cost) || 0), 0);

  async function save() {
    setError(null);
    if (clean.length === 0) {
      setError("Add at least one product and how many came in.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/shop/stock-in", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: clean.map((l) => ({
            product: l.product,
            qty: Number(l.qty),
            unit_cost: Number(l.cost) || 0,
          })),
          supplier: supplier.trim() || null,
          payment_mode: mode,
          ...(branch ? { branch_name: branch } : {}),
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(`Stock added — ${rs(total)} recorded as spent.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title="Stock in"
      subtitle="What you bought to sell, and what it cost."
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : `Add stock · ${rs(total)}`}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        {lines.map((l, i) => (
          <div key={i} className="grid grid-cols-2 gap-2 pb-3 border-b border-[#232D28]">
            <select
              aria-label="Product"
              className="ng-input col-span-2"
              value={l.product}
              onChange={(e) => {
                const p = products.find((x) => x.name === e.target.value);
                patch(i, {
                  product: e.target.value,
                  cost: p?.cost_price ? String(p.cost_price) : l.cost,
                });
              }}
            >
              {products.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.product_name}
                </option>
              ))}
            </select>
            <input
              aria-label="How many"
              className="ng-input font-mono"
              inputMode="numeric"
              placeholder="How many"
              value={l.qty}
              onChange={(e) => patch(i, { qty: e.target.value })}
            />
            <input
              aria-label="Cost of one"
              className="ng-input font-mono"
              inputMode="decimal"
              placeholder="Cost of one"
              value={l.cost}
              onChange={(e) => patch(i, { cost: e.target.value })}
            />
            {lines.length > 1 && (
              <button
                type="button"
                className="col-span-2 justify-self-end text-[13px] text-[#8A9791] hover:text-[#E6EDEA]"
                onClick={() => setLines((rows) => rows.filter((_, j) => j !== i))}
              >
                Remove
              </button>
            )}
          </div>
        ))}
        <button
          type="button"
          className="ng-btn ng-btn-secondary self-start text-[13px]"
          onClick={() =>
            setLines((rows) => [
              ...rows,
              {
                product: first?.name ?? "",
                qty: "",
                cost: first?.cost_price ? String(first.cost_price) : "",
              },
            ])
          }
        >
          + Another product
        </button>

        <div>
          <label className="ng-label" htmlFor="si-supplier">
            Bought from
          </label>
          <input
            id="si-supplier"
            className="ng-input"
            value={supplier}
            onChange={(e) => setSupplier(e.target.value)}
            placeholder="Optional"
            autoComplete="off"
          />
        </div>
        <div>
          <span className="ng-label">Paid by</span>
          <ModeButtons mode={mode} onChange={setMode} />
        </div>
        <p className="text-xs text-[#8A9791]">
          Recorded as a pass-through cost, so Profit First is worked out on what the shop
          actually earns, not on its turnover.
        </p>

      </div>
    </Sheet>
  );
}

// ── Count and collect ───────────────────────────────────────────────────────

function CountSheet({
  branch,
  onClose,
  onDone,
}: {
  branch: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [sheet, setSheet] = useState<ShopCountSheet | null>(null);
  const [counted, setCounted] = useState<Record<string, string>>({});
  const [lost, setLost] = useState<Record<string, string>>({});
  const [cash, setCash] = useState("");
  const [upi, setUpi] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      const res = await fetch("/api/shop/count");
      if (res.ok) setSheet((await res.json()) as ShopCountSheet | null);
      else setError(await readError(res));
    })();
  }, []);

  // Only the products actually counted take part; a blank row is left alone.
  const rows = (sheet?.lines ?? []).map((l) => {
    const raw = counted[l.product];
    const has = raw !== undefined && raw !== "";
    const n = has ? Number(raw) || 0 : l.expected;
    const missing = has ? Math.max(0, l.expected - n) : 0;
    const gone = Math.min(missing, Math.max(0, Number(lost[l.product]) || 0));
    return { ...l, has, n, missing, gone, sold: missing - gone, surplus: has ? Math.max(0, n - l.expected) : 0 };
  });
  const soldValue = rows.reduce((s, r) => s + r.sold * r.sell_price, 0);
  const soldUnits = rows.reduce((s, r) => s + r.sold, 0);
  const collected = (Number(cash) || 0) + (Number(upi) || 0);
  const short = Math.max(0, Math.round((soldValue - collected) * 100) / 100);
  const over = Math.max(0, Math.round((collected - soldValue) * 100) / 100);
  const any = rows.some((r) => r.has);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/shop/count", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          counts: rows
            .filter((r) => r.has)
            .map((r) => ({ product: r.product, counted: r.n, lost: r.gone })),
          cash_collected: Number(cash) || 0,
          upi_collected: Number(upi) || 0,
          ...(branch ? { branch_name: branch } : {}),
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      const body = (await res.json()) as ShopCountResult;
      onDone(
        body.sold_units > 0
          ? `Count saved — ${body.sold_units} sold, ${rs(body.collected)} collected${
              body.short > 0 ? `, ${rs(body.short)} short` : ""
            }.`
          : "Count saved."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open
      title="Count and collect"
      subtitle="For a fridge or machine nobody stands at."
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy || !any || over > 1}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : "Save the count"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="text-[13px] text-[#8A9791] leading-relaxed">
          Count what is left of each product. What is missing was sold — unless you mark some as
          spoiled. Then enter the money that came out.
        </p>

        {!sheet && !error && <div className="text-sm text-[#8A9791]">Loading…</div>}

        <ul className="flex flex-col">
          {rows.map((r) => (
            <li key={r.product} className="py-2.5 border-b border-[#E6EDEA]/[0.05] last:border-b-0">
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-[#E6EDEA] truncate">{r.product_name}</div>
                  <div className="text-xs text-[#8A9791]">
                    should be <span className="font-mono">{r.expected}</span>
                    {r.has && r.missing > 0 ? (
                      <span className="text-[#34D399]"> · {r.sold} sold</span>
                    ) : null}
                    {r.surplus > 0 ? (
                      <span className="text-[#FBBF24]"> · {r.surplus} more than expected</span>
                    ) : null}
                  </div>
                </div>
                <input
                  aria-label={`Counted ${r.product_name}`}
                  className="ng-input font-mono !w-[84px] text-center"
                  inputMode="numeric"
                  placeholder="Left"
                  value={counted[r.product] ?? ""}
                  onChange={(e) => setCounted((c) => ({ ...c, [r.product]: e.target.value }))}
                />
              </div>
              {r.has && r.missing > 0 && (
                <label className="mt-2 flex items-center justify-end gap-2 text-xs text-[#8A9791]">
                  of those, spoiled or damaged
                  <input
                    aria-label={`Spoiled ${r.product_name}`}
                    className="ng-input font-mono !w-[84px] !min-h-[36px] text-center"
                    inputMode="numeric"
                    placeholder="0"
                    value={lost[r.product] ?? ""}
                    onChange={(e) => setLost((c) => ({ ...c, [r.product]: e.target.value }))}
                  />
                </label>
              )}
            </li>
          ))}
        </ul>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="ct-cash">
              Cash collected
            </label>
            <input
              id="ct-cash"
              className="ng-input font-mono"
              inputMode="decimal"
              placeholder="0"
              value={cash}
              onChange={(e) => setCash(e.target.value)}
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="ct-upi">
              UPI received
            </label>
            <input
              id="ct-upi"
              className="ng-input font-mono"
              inputMode="decimal"
              placeholder="0"
              value={upi}
              onChange={(e) => setUpi(e.target.value)}
            />
          </div>
        </div>

        <div className="rounded-lg bg-[#0F1512] px-3.5 py-3 flex flex-col gap-1.5 text-[13px]">
          <div className="flex justify-between gap-3">
            <span className="text-[#8A9791]">{soldUnits} sold, worth</span>
            <span className="font-mono text-[#E6EDEA]">{rs(soldValue)}</span>
          </div>
          <div className="flex justify-between gap-3">
            <span className="text-[#8A9791]">Collected</span>
            <span className="font-mono text-[#34D399]">{rs(collected)}</span>
          </div>
          {short > 0 && (
            <div className="flex justify-between gap-3">
              <span className="text-[#FBBF24]">Short</span>
              <span className="font-mono text-[#FBBF24]">{rs(short)}</span>
            </div>
          )}
        </div>
        {over > 1 && (
          <p role="alert" className="text-sm text-[#F87171]">
            {rs(over)} more was collected than the missing stock explains. A delivery has
            probably not been entered — add it under Stock in, then count again.
          </p>
        )}
        {short > 0 && collected > 0 && (
          <p className="text-xs text-[#8A9791]">
            The books will show the {rs(collected)} actually collected. The {rs(short)} gap is
            kept on the count so you can see how often it happens.
          </p>
        )}

      </div>
    </Sheet>
  );
}

// ── The counter ─────────────────────────────────────────────────────────────

export default function ShopPage() {
  const [data, setData] = useState<ShopProducts | null>(null);
  const [today, setToday] = useState<ShopToday | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [basket, setBasket] = useState<Record<string, number>>({});
  const [sheet, setSheet] = useState<"pay" | "stock" | "count" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // The counter's branch: its sales and its stock are filed there.
  const [desk] = useDeskBranch();

  const load = useCallback(async () => {
    const res = await fetch("/api/shop/products");
    if (!res.ok) {
      setError(await readError(res));
    } else {
      setError(null);
      const body = (await res.json()) as ShopProducts | null;
      setData(body && Array.isArray(body.products) ? body : null);
    }
    setLoading(false);
    const t = await fetch("/api/shop/today");
    if (t.ok) {
      const body = (await t.json()) as ShopToday | null;
      setToday(body && Array.isArray(body.sales) ? body : null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await load();
    })();
  }, [load]);

  const products = useMemo(() => data?.products ?? [], [data]);
  const lines = products
    .filter((p) => (basket[p.name] ?? 0) > 0)
    .map((p) => ({ product: p, qty: basket[p.name] }));
  const units = lines.reduce((s, l) => s + l.qty, 0);
  const total = lines.reduce((s, l) => s + l.qty * l.product.sell_price, 0);

  function setQty(name: string, qty: number) {
    setBasket((b) => {
      const next = { ...b };
      if (qty > 0) next[name] = qty;
      else delete next[name];
      return next;
    });
  }

  if (error === NOT_READY) {
    return (
      <NotReady
        what="The Shop"
        purpose="A counter for drinks, snacks and supplements: quick sales, stock in, and a count for a fridge or vending machine."
      />
    );
  }

  function done(message: string) {
    setSheet(null);
    setBasket({});
    setNotice(message);
    load();
  }

  return (
    <div className="flex flex-col gap-4 sm:gap-6 pb-20 sm:pb-0">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Operations</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            Shop
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5">
            {today
              ? `${rs(today.total)} today from ${today.count} ${today.count === 1 ? "sale" : "sales"}`
              : "Drinks, snacks and anything else sold over the counter."}
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            className="ng-btn ng-btn-secondary flex-1 sm:flex-none"
            onClick={() => setSheet("stock")}
            disabled={products.length === 0}
          >
            Stock in
          </button>
          <button
            type="button"
            className="ng-btn ng-btn-secondary flex-1 sm:flex-none"
            onClick={() => setSheet("count")}
            disabled={products.length === 0}
          >
            Count
          </button>
          <Link href="/shop-products" className="ng-btn ng-btn-ghost">
            Products
          </Link>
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

      {error && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {error}
        </div>
      )}

      {!loading && !error && products.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">Nothing on the shelf yet</div>
          <p className="text-[13px] text-[#8A9791] max-w-[44ch]">
            Add what you sell — a name and a price is enough. Then record what you bought, and
            sell from here.
          </p>
          <Link href="/shop-products" className="ng-btn ng-btn-primary mt-1">
            Add products
          </Link>
        </div>
      )}

      {/* The shelf: tap to add one */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5 sm:gap-3">
        {products.map((p) => {
          const qty = basket[p.name] ?? 0;
          return (
            <div
              key={p.name}
              className={`ng-card relative flex flex-col ${qty > 0 ? "!shadow-[0_0_0_1px_#34D399]" : ""}`}
            >
              <button
                type="button"
                onClick={() => setQty(p.name, qty + 1)}
                className="flex flex-col gap-2 p-3.5 text-left min-h-[104px] rounded-[14px] active:bg-[#E6EDEA]/[0.05]"
              >
                <span className="text-[15px] leading-snug text-[#E6EDEA] line-clamp-2">
                  {p.product_name}
                </span>
                <span className="mt-auto flex items-end justify-between gap-2">
                  <span className="font-mono text-lg leading-none text-[#E6EDEA]">
                    {rs(p.sell_price)}
                  </span>
                  <span
                    className={`ng-tag font-mono ${
                      p.stock <= 0 ? "ng-tag-danger" : p.low ? "ng-tag-warn" : ""
                    }`}
                  >
                    {p.stock <= 0 ? "none left?" : `${p.stock} left`}
                  </span>
                </span>
              </button>
              {qty > 0 && (
                <div className="flex items-center justify-between gap-2 px-2 pb-2">
                  <Stepper qty={qty} label={p.product_name} onChange={(q) => setQty(p.name, q)} />
                  <span className="font-mono text-sm text-[#34D399] pr-1.5">
                    {rs(qty * p.sell_price)}
                  </span>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Today's sales */}
      {today && today.sales.length > 0 && (
        <section className="ng-card overflow-hidden">
          <div className="flex items-baseline gap-3 px-4 py-3.5 border-b border-[#232D28]">
            <h2 className="text-[15px] font-medium text-[#E6EDEA]">Today</h2>
            <span className="text-xs text-[#8A9791]">
              {Object.entries(today.by_mode)
                .map(([m, v]) => `${m} ${rs(v)}`)
                .join(" · ")}
            </span>
            <span className="font-mono text-sm text-[#34D399] ml-auto">{rs(today.total)}</span>
          </div>
          <ul>
            {today.sales.slice(0, 12).map((s) => (
              <li
                key={s.name}
                className="flex items-center gap-3 px-4 py-2.5 border-b border-[#E6EDEA]/[0.05] last:border-b-0"
              >
                <span className="font-mono text-xs text-[#8A9791] w-[52px] flex-none">{s.time}</span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-[#E6EDEA] truncate">{s.items_text}</div>
                  <div className="text-xs text-[#8A9791] truncate">
                    {[s.kind === "Count" ? "from a count" : null, s.member_name, s.payment_mode]
                      .filter(Boolean)
                      .join(" · ")}
                  </div>
                </div>
                <span className="font-mono text-sm text-[#E6EDEA]">{rs(s.total)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* The basket, always in thumb reach */}
      {units > 0 && (
        <div className="fixed left-0 right-0 z-40 px-4 sm:static sm:px-0 bottom-[calc(58px+env(safe-area-inset-bottom)+12px)] md:bottom-6">
          <button
            type="button"
            onClick={() => setSheet("pay")}
            className="ng-btn ng-btn-primary w-full sm:w-auto sm:min-w-[320px] !min-h-[54px] justify-between px-5 text-[15px] shadow-[0_8px_24px_rgba(0,0,0,0.5)]"
          >
            <span>
              {units} {units === 1 ? "item" : "items"}
            </span>
            <span className="font-mono">Take {rs(total)} →</span>
          </button>
        </div>
      )}

      {sheet === "pay" && (
        <PaySheet
          lines={lines}
          setQty={setQty}
          branch={desk}
          onClose={() => setSheet(null)}
          onDone={done}
        />
      )}
      {sheet === "stock" && (
        <StockInSheet
          products={products}
          branch={desk}
          onClose={() => setSheet(null)}
          onDone={done}
        />
      )}
      {sheet === "count" && (
        <CountSheet branch={desk} onClose={() => setSheet(null)} onDone={done} />
      )}
    </div>
  );
}
