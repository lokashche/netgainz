"use client";

// What the Shop sells: a name, the price on the shelf, what one costs to buy.
// The price is the price the customer pays — GST, where it applies, is inside it.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Sheet from "@/app/components/Sheet";
import NotReady from "@/app/components/NotReady";
import { extractFrappeError, NOT_READY } from "@/lib/frappe";
import type { Capabilities, ShopProduct, ShopProducts, ShopReport } from "@/lib/types";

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

function ProductSheet({
  product,
  taxRates,
  onClose,
  onDone,
}: {
  product: ShopProduct | null;
  taxRates: number[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [name, setName] = useState(product?.product_name ?? "");
  const [price, setPrice] = useState(product ? String(product.sell_price) : "");
  const [cost, setCost] = useState(product?.cost_price ? String(product.cost_price) : "");
  const [rate, setRate] = useState(product ? product.gst_rate : 0);
  const [hsn, setHsn] = useState(product?.gst_hsn_code ?? "");
  const [low, setLow] = useState(product?.low_stock_at ? String(product.low_stock_at) : "");
  const [active, setActive] = useState(product ? product.is_active === 1 : true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const priceNumber = Number(price) || 0;
  const costNumber = Number(cost) || 0;
  // What is left of the shelf price after GST and the cost of the item.
  const net = rate > 0 ? priceNumber / (1 + rate / 100) : priceNumber;
  const margin = net - costNumber;

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError("Give the product a name.");
      return;
    }
    if (priceNumber <= 0) {
      setError("Enter the price a customer pays.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/shop/products", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(product ? { name: product.name } : {}),
          product_name: name.trim(),
          sell_price: priceNumber,
          cost_price: costNumber,
          gst_rate: rate,
          gst_hsn_code: hsn.trim() || null,
          low_stock_at: Number(low) || 0,
          is_active: active ? 1 : 0,
        }),
      });
      if (!res.ok) {
        setError(await readError(res));
        return;
      }
      onDone(product ? `${name.trim()} saved.` : `${name.trim()} added.`);
    } finally {
      setBusy(false);
    }
  }

  const rates = Array.from(new Set([0, ...taxRates, rate])).sort((a, b) => a - b);

  return (
    <Sheet
      open
      title={product ? product.product_name : "Add a product"}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : product ? "Save" : "Add product"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        {!product && (
          <div>
            <label className="ng-label" htmlFor="pr-name">
              Name
            </label>
            <input
              id="pr-name"
              className="ng-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Water 1 L"
              autoComplete="off"
            />
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="pr-price">
              Price on the shelf
            </label>
            <input
              id="pr-price"
              className="ng-input font-mono"
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              placeholder="20"
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="pr-cost">
              Costs you
            </label>
            <input
              id="pr-cost"
              className="ng-input font-mono"
              inputMode="decimal"
              value={cost}
              onChange={(e) => setCost(e.target.value)}
              placeholder="14"
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="pr-gst">
              GST inside the price
            </label>
            <select
              id="pr-gst"
              className="ng-input"
              value={rate}
              onChange={(e) => setRate(Number(e.target.value))}
            >
              {rates.map((r) => (
                <option key={r} value={r}>
                  {r === 0 ? "None" : `${r}%`}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="ng-label" htmlFor="pr-hsn">
              HSN code
            </label>
            <input
              id="pr-hsn"
              className="ng-input font-mono"
              inputMode="numeric"
              value={hsn}
              onChange={(e) => setHsn(e.target.value)}
              placeholder="Optional"
              autoComplete="off"
            />
          </div>
        </div>
        {priceNumber > 0 && costNumber > 0 && (
          <p className="text-xs text-[#8A9791] -mt-1">
            You keep{" "}
            <span className={`font-mono ${margin >= 0 ? "text-[#34D399]" : "text-[#F87171]"}`}>
              {rs(Math.round(margin * 100) / 100)}
            </span>{" "}
            on each one{rate > 0 ? ` after ${rs(Math.round((priceNumber - net) * 100) / 100)} GST` : ""}.
          </p>
        )}
        <div>
          <label className="ng-label" htmlFor="pr-low">
            Warn me when fewer than
          </label>
          <input
            id="pr-low"
            className="ng-input font-mono"
            inputMode="numeric"
            value={low}
            onChange={(e) => setLow(e.target.value)}
            placeholder="No warning"
          />
        </div>
        {product && (
          <label className="flex items-center justify-between gap-3 min-h-[44px] cursor-pointer">
            <span className="text-sm text-[#E6EDEA]">Still on sale</span>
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

export default function ShopProductsPage() {
  const [data, setData] = useState<ShopProducts | null>(null);
  const [report, setReport] = useState<ShopReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isOwner, setIsOwner] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  // undefined = closed, null = adding, a product = editing it.
  const [editing, setEditing] = useState<ShopProduct | null | undefined>(undefined);

  const load = useCallback(async () => {
    const res = await fetch("/api/shop/products?all=1");
    if (!res.ok) {
      setError(await readError(res));
    } else {
      setError(null);
      const body = (await res.json()) as ShopProducts | null;
      setData(body && Array.isArray(body.products) ? body : null);
    }
    setLoading(false);
    const rep = await fetch("/api/shop/report?months=1");
    if (rep.ok) {
      const body = (await rep.json()) as ShopReport | null;
      setReport(body && Array.isArray(body.products) ? body : null);
    }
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

  const products = data?.products ?? [];
  const sold = new Map((report?.products ?? []).map((r) => [r.product, r]));

  if (error === NOT_READY) {
    return (
      <NotReady
        what="The Shop"
        purpose="A counter for drinks, snacks and supplements: quick sales, stock in, and a count for a fridge or vending machine."
      />
    );
  }


  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Setup</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            Shop products
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5">
            What you sell over the counter, and what each one earns.
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/shop" className="ng-btn ng-btn-secondary">
            Go to the shop
          </Link>
          {isOwner && (
            <button type="button" className="ng-btn ng-btn-primary" onClick={() => setEditing(null)}>
              <span aria-hidden="true" className="text-base leading-none">+</span> Add product
            </button>
          )}
        </div>
      </div>

      {notice && (
        <div role="status" className="px-4 py-3 rounded-lg bg-[#34D399]/[0.1] text-sm text-[#D1FAE5]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {error}
        </div>
      )}

      {/* The last month in four figures */}
      {report && products.length > 0 && (
        <section className="ng-hero grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5 p-4 sm:px-[26px] sm:py-[22px]">
          {[
            { k: "Sold this month", v: rs(report.sales), n: "before GST", tone: "text-[#E6EDEA]" },
            {
              k: "Kept",
              v: rs(report.margin),
              n: report.margin_pct !== null ? `${report.margin_pct}% of sales` : "after cost",
              tone: "text-[#34D399]",
            },
            {
              k: "Lost",
              v: rs(report.loss_value),
              n: "spoiled, damaged or missing",
              tone: report.loss_value > 0 ? "text-[#FBBF24]" : "text-[#8A9791]",
            },
            {
              k: "On the shelf",
              v: rs(data?.stock_value ?? report.stock_value),
              n: data?.low_count ? `${data.low_count} running low` : "at cost",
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

      {!loading && !error && products.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">No products yet</div>
          <p className="text-[13px] text-[#8A9791] max-w-[44ch]">
            Start with the few things that sell most — water, a soft drink, a protein bar.
          </p>
          {isOwner && (
            <button type="button" className="ng-btn ng-btn-primary mt-1" onClick={() => setEditing(null)}>
              Add your first product
            </button>
          )}
        </div>
      )}

      {products.length > 0 && (
        <section className="ng-card overflow-hidden">
          <ul>
            {products.map((p) => {
              const r = sold.get(p.name);
              return (
                <li key={p.name} className="border-b border-[#E6EDEA]/[0.05] last:border-b-0">
                  <button
                    type="button"
                    disabled={!isOwner}
                    onClick={() => setEditing(p)}
                    className="w-full flex items-center gap-3 px-4 py-3 min-h-[64px] text-left hover:bg-[#E6EDEA]/[0.04] transition-colors disabled:cursor-default"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span
                          className={`text-[15px] truncate ${
                            p.is_active ? "text-[#E6EDEA]" : "text-[#8A9791]"
                          }`}
                        >
                          {p.product_name}
                        </span>
                        {!p.is_active && <span className="ng-tag">Off sale</span>}
                      </span>
                      <span className="block text-xs text-[#8A9791] truncate">
                        costs {rs(p.cost_price)}
                        {p.gst_rate > 0 ? ` · GST ${p.gst_rate}%` : ""}
                        {r && r.units > 0 ? ` · ${r.units} sold this month` : ""}
                      </span>
                    </span>
                    <span
                      className={`ng-tag font-mono ${
                        p.stock <= 0 ? "ng-tag-danger" : p.low ? "ng-tag-warn" : ""
                      }`}
                    >
                      {p.stock} left
                    </span>
                    <span className="font-mono text-[15px] text-[#E6EDEA] w-[64px] text-right">
                      {rs(p.sell_price)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {editing !== undefined && (
        <ProductSheet
          key={editing?.name ?? "new"}
          product={editing}
          taxRates={data?.tax_rates ?? []}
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
