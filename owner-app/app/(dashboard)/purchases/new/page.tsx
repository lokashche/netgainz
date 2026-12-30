"use client";

// A supplier's bill, typed the way it is printed. What is typed is kept on this phone
// until it is saved, so a call in the middle loses nothing.

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import PhotoPick from "@/app/components/PhotoPick";
import PickField from "@/app/components/PickField";
import PartySheet, { PartyNote } from "@/app/components/PartySheet";
import Sheet from "@/app/components/Sheet";
import { FullScreen, Loading, NumInput, Problem, Sum } from "@/app/components/kit";
import { call, newTap, photoUrl, rs, type Goods, type GoodsList } from "@/lib/orders";
import type { BillOptions } from "@/lib/bills";
import { todayString } from "@/lib/slots";

type Known = { name: string; supplier_name: string; gstin: string | null; mobile_no: string | null; last?: string | null };
type Row = { item: string; qty: string; cost: string; sells: string; keep: boolean; photo?: string };
type Form = {
  tap: string;
  supplier: string;
  billNo: string;
  billDate: string;
  due: string;
  rows: Row[];
  rate: number;
  hsn: string;
  unit: string;
  printed: string;
};

const DRAFT = "netgainz-supplier-bill";
const TERMS = 45;
const EMPTY: Row = { item: "", qty: "", cost: "", sells: "", keep: false };
const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

function plusDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(d.getTime())) return "";
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function blank(options: BillOptions): Form {
  return {
    tap: newTap(),
    supplier: "",
    billNo: "",
    billDate: todayString(),
    due: "",
    rows: [EMPTY],
    rate: options.new_item.gst_rate,
    hsn: options.new_item.gst_hsn_code,
    unit: "Nos",
    printed: "",
  };
}

function saved(): Form | null {
  try {
    const draft = JSON.parse(localStorage.getItem(DRAFT) ?? "null") as Form | null;
    return draft?.rows?.length ? draft : null;
  } catch {
    return null;
  }
}
const forget = () => {
  try {
    localStorage.removeItem(DRAFT);
  } catch {}
};
const started = (f: Form) => !!(f.supplier.trim() || f.billNo.trim() || f.rows.some((r) => r.item.trim() || r.qty || r.cost));

export default function NewSupplierBillPage() {
  const router = useRouter();
  const [goods, setGoods] = useState<Goods[]>([]);
  const [suppliers, setSuppliers] = useState<Known[]>([]);
  const [options, setOptions] = useState<BillOptions | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [resumed, setResumed] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [details, setDetails] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void Promise.all([
      call<GoodsList>("/api/goods"),
      call<Known[]>("/api/purchases"),
      call<BillOptions>("/api/bills/options"),
    ]).then(([stock, people, opts]) => {
      if (!alive) return;
      const failed = stock.error ?? people.error ?? opts.error;
      if (failed || !stock.data || !people.data || !opts.data) return setError(failed ?? null);
      setGoods(stock.data.goods);
      setSuppliers(people.data);
      setOptions(opts.data);
      const draft = saved();
      setResumed(!!draft);
      setForm(draft ?? blank(opts.data));
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!form || !started(form)) return;
    try {
      localStorage.setItem(DRAFT, JSON.stringify(form));
    } catch {
      // Too many photos for this phone to hold: keep what was typed.
      try {
        localStorage.setItem(DRAFT, JSON.stringify({ ...form, rows: form.rows.map((r) => ({ ...r, photo: undefined })) }));
      } catch {}
    }
  }, [form]);

  const stay = useCallback(() => setLeaving(false), []);
  const closeDetails = useCallback(() => setDetails(false), []);

  function leave() {
    if (form && started(form)) setLeaving(true);
    else router.push("/purchases");
  }

  if (!form || !options)
    return (
      <FullScreen title="Supplier bill" back="Close" onBack={() => router.push("/purchases")}>
        {error ? <Problem>{error}</Problem> : <Loading />}
      </FullScreen>
    );

  const set = (change: Partial<Form>) => {
    setError(null);
    setForm({ ...form, ...change });
  };
  const patch = (i: number, change: Partial<Row>) =>
    set({ rows: form.rows.map((r, j) => (j === i ? { ...r, ...change } : r)) });

  const from = suppliers.find((s) => same(s.supplier_name, form.supplier));
  const chargesGst = !!from?.gstin;
  const find = (name: string) => goods.find((g) => same(g.goods_name, name));
  const photos = Object.fromEntries(goods.map((g) => [g.goods_name, photoUrl(g.name, g.photo)]));
  const used = form.rows.filter((r) => r.item.trim() || r.qty || r.cost);
  const fresh = used.filter((r) => r.item.trim() && !find(r.item));
  const amount = (r: Row) => (Number(r.qty) || 0) * (Number(r.cost) || 0);
  const cost = used.reduce((s, r) => s + amount(r), 0);
  const gst = chargesGst
    ? used.reduce((s, r) => s + (amount(r) * (find(r.item)?.gst_rate ?? form.rate)) / 100, 0)
    : 0;
  const total = cost + gst;
  const printed = Number(form.printed) || 0;
  const off = printed - total;
  const due = form.due || plusDays(form.billDate, TERMS);

  async function save() {
    if (!form) return;
    if (!form.supplier.trim()) return setError("Who is this bill from?");
    if (!form.billNo.trim()) return setError("Type the bill number printed on it.");
    if (!used.length) return setError("Add at least one item and how many came in.");
    const short = used.find((r) => !r.item.trim() || !(Number(r.qty) > 0) || !(Number(r.cost) > 0));
    if (short)
      return setError(
        short.item.trim() ? `${short.item.trim()} needs how many came in and what one cost.` : "One line has no item. Choose it, or remove the line."
      );
    setBusy(true);
    setError(null);
    const res = await call<{ bill: string }>("/api/purchases", {
      supplier: from?.supplier_name ?? form.supplier.trim(),
      bill_no: form.billNo.trim(),
      bill_date: form.billDate || null,
      due_date: due || null,
      items: used.map((r) => {
        const has = find(r.item);
        return {
          goods_item: has?.name ?? r.item.trim(),
          qty: Number(r.qty),
          unit_cost: Number(r.cost),
          ...(r.photo ? { photo: r.photo } : {}),
          ...(has ? {} : { sell_price: Number(r.sells) || 0, not_for_sale: r.keep ? 1 : 0 }),
        };
      }),
      new_items: fresh.length ? { gst_rate: form.rate, gst_hsn_code: form.hsn, unit: form.unit } : null,
      request_id: form.tap,
    });
    if (res.data) {
      forget();
      return router.replace(`/purchases/${encodeURIComponent(res.data.bill)}`);
    }
    setBusy(false);
    setError(res.error);
  }

  return (
    <FullScreen
      title="Supplier bill"
      back="Close"
      onBack={leave}
      footer={
        <div className="flex flex-col gap-3 max-w-2xl mx-auto">
          <Problem>{error}</Problem>
          <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
            {busy ? "Saving…" : `Save bill · ${rs(total)}`}
          </button>
        </div>
      }
    >
      <div className="max-w-2xl mx-auto flex flex-col gap-6">
        {resumed && (
          <div className="flex items-center justify-between gap-3 rounded-lg bg-[#1F2A25] px-3.5 py-2 text-[15px] text-[#C9D5CF]">
            You had started this bill.
            <button
              type="button"
              className="text-[#34D399] min-h-[44px] px-2"
              onClick={() => {
                forget();
                setResumed(false);
                setForm(blank(options));
              }}
            >
              Start again
            </button>
          </div>
        )}
        <section className="flex flex-col gap-4">
          <PickField
            label="Supplier"
            noun="supplier"
            value={form.supplier}
            onChange={(v) => set({ supplier: v })}
            choices={suppliers.map((s) => ({
              label: s.supplier_name,
              sub: [s.mobile_no, s.gstin && `GST ${s.gstin}`].filter(Boolean).join(" · "),
              also: `${s.mobile_no ?? ""} ${s.gstin ?? ""}`,
              last: s.last,
            }))}
            placeholder="Choose a supplier"
            search="Name, phone or GST number"
          />
          <PartyNote kind="supplier" known={from} typed={form.supplier} onOpen={() => setDetails(true)} />
          <label>
            <span className="ng-label">Bill number</span>
            <input className="ng-input ng-fig" value={form.billNo} onChange={(e) => set({ billNo: e.target.value })} autoComplete="off" />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="min-w-0">
              <span className="ng-label">Bill date</span>
              <input
                type="date"
                className="ng-input ng-fig"
                value={form.billDate}
                max={todayString()}
                onChange={(e) => set({ billDate: e.target.value })}
              />
            </label>
            <label className="min-w-0">
              <span className="ng-label">Pay by</span>
              <input type="date" className="ng-input ng-fig" value={due} onChange={(e) => set({ due: e.target.value })} />
            </label>
          </div>
        </section>

        <section className="flex flex-col gap-3" aria-label="Items on the bill">
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">Items on the bill</h2>
          {form.rows.map((r, i) => {
            const has = find(r.item);
            const isNew = !!r.item.trim() && !has;
            return (
              <div key={i} className="ng-card p-4 flex flex-col gap-3">
                <PickField
                  label={`Item ${i + 1}`}
                  noun="item"
                  big
                  value={r.item}
                  onChange={(v) => patch(i, { item: v })}
                  choices={goods
                    .filter((g) => g.track_stock || !g.sell_price)
                    .map((g) => ({
                      label: g.goods_name,
                      sub: g.track_stock ? `${g.on_hand} in stock` : "Not for sale",
                      photo: photos[g.goods_name],
                    }))}
                  placeholder="Choose an item, or add a new one"
                  search="Name or code"
                />
                {!!r.item.trim() && (
                  <p className="text-sm text-[#9CAAA4] -mt-1">
                    {has
                      ? has.track_stock
                        ? `${has.on_hand} in stock now. This bill adds to it.`
                        : "Not for sale, so it is not counted in Stock."
                      : r.keep
                        ? "New. Not for sale, so it is not counted in Stock."
                        : "New item. Saving this bill adds it to Stock."}
                  </p>
                )}
                {!!r.item.trim() && !r.keep && (
                  <PhotoPick
                    picture={r.photo ?? photos[find(r.item)?.goods_name ?? ""]}
                    onPick={(photo) => patch(i, { photo })}
                    onRemove={r.photo ? () => patch(i, { photo: undefined }) : undefined}
                  />
                )}
                <div className="grid grid-cols-2 gap-3">
                  <label>
                    <span className="ng-label">How many</span>
                    <NumInput value={r.qty} onChange={(v) => patch(i, { qty: v })} />
                  </label>
                  <label>
                    <span className="ng-label">Cost of one</span>
                    <NumInput value={r.cost} onChange={(v) => patch(i, { cost: v })} />
                  </label>
                </div>
                {isNew && (
                  <div className="grid grid-cols-2 gap-3 items-end">
                    {!r.keep && (
                      <label>
                        <span className="ng-label">You sell it at</span>
                        <NumInput value={r.sells} placeholder="Later" onChange={(v) => patch(i, { sells: v })} />
                      </label>
                    )}
                    <label className={`flex items-center gap-2.5 min-h-[48px] text-[15px] text-[#C9D5CF] ${r.keep ? "col-span-2" : ""}`}>
                      <input
                        type="checkbox"
                        className="w-5 h-5 accent-[#34D399]"
                        checked={r.keep}
                        onChange={(e) => patch(i, { keep: e.target.checked })}
                      />
                      Not for sale{r.keep ? ", like packing" : ""}
                    </label>
                  </div>
                )}
                <div className="flex items-center justify-between min-h-[36px]">
                  <span className="ng-fig text-base text-[#E6EDEA]">{amount(r) > 0 ? rs(amount(r)) : ""}</span>
                  {form.rows.length > 1 && (
                    <button
                      type="button"
                      className="min-h-[44px] -my-1 px-2 text-[15px] text-[#9CAAA4] hover:text-[#E6EDEA]"
                      onClick={() => set({ rows: form.rows.filter((_, j) => j !== i) })}
                    >
                      Remove
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          <button type="button" className="ng-btn ng-btn-secondary" onClick={() => set({ rows: [...form.rows, EMPTY] })}>
            + Another item
          </button>
        </section>

        {fresh.length > 0 && (
          <section className="ng-card p-4 flex flex-col gap-3">
            <p className="text-[15px] text-[#C9D5CF]">
              For the {fresh.length === 1 ? "new item" : `${fresh.length} new items`}, as printed on the bill:
            </p>
            <div className="grid grid-cols-3 gap-2">
              <label>
                <span className="ng-label">HSN</span>
                <input className="ng-input ng-fig !px-2.5" inputMode="numeric" value={form.hsn} onChange={(e) => set({ hsn: e.target.value })} autoComplete="off" />
              </label>
              <label>
                <span className="ng-label">GST</span>
                <select className="ng-input !px-2.5" value={form.rate} onChange={(e) => set({ rate: Number(e.target.value) })}>
                  {options.gst_rates.map((x) => (
                    <option key={x} value={x}>
                      {x}%
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="ng-label">Counted in</span>
                <select className="ng-input !px-2.5" value={form.unit} onChange={(e) => set({ unit: e.target.value })}>
                  <option value="Nos">Pieces</option>
                  <option value="Set">Sets</option>
                </select>
              </label>
            </div>
          </section>
        )}

        <section className="flex flex-col gap-4">
          <dl className="flex flex-col gap-2.5">
            <Sum label="Goods, before GST" value={rs(cost)} />
            <Sum label="GST you can claim back" value={rs(gst)} />
            <Sum label="Total" value={rs(total)} strong />
          </dl>
          <label>
            <span className="ng-label">Total printed on the bill, to check</span>
            <NumInput value={form.printed} onChange={(v) => set({ printed: v })} />
          </label>
          {printed > 0 && total > 0 && (
            <p className={`text-[15px] ${Math.abs(off) <= 1 ? "text-[#34D399]" : "text-[#FBBF24]"}`}>
              {Math.abs(off) <= 1
                ? "It matches the bill."
                : `The bill says ${rs(Math.abs(off))} ${off > 0 ? "more" : "less"}. Check the lines above.`}
            </p>
          )}
        </section>
      </div>

      {details && (
        <PartySheet
          kind="supplier"
          name={from?.name}
          typed={form.supplier.trim()}
          onClose={closeDetails}
          onDone={(savedAs) => {
            setDetails(false);
            set({ supplier: savedAs });
            void call<Known[]>("/api/purchases").then((res) => {
              if (res.data) setSuppliers(res.data);
              else setError(res.error);
            });
          }}
        />
      )}
      {leaving && (
        <Sheet
          open
          title="Leave this bill?"
          subtitle="What you typed stays on this phone. You can finish it later."
          onClose={stay}
          footer={
            <div className="grid grid-cols-2 gap-3">
              <button type="button" className="ng-btn ng-btn-secondary" onClick={() => router.push("/purchases")}>
                Finish later
              </button>
              <button type="button" className="ng-btn ng-btn-primary" onClick={stay}>
                Keep working
              </button>
            </div>
          }
        >
          <button
            type="button"
            className="text-[15px] text-[#FCA5A5] min-h-[44px]"
            onClick={() => {
              forget();
              router.push("/purchases");
            }}
          >
            Throw it away
          </button>
        </Sheet>
      )}
    </FullScreen>
  );
}
