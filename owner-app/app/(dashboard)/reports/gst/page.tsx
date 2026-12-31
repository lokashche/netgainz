"use client";

// GST for a month — what goes in the return, and the invoice or bill behind each figure.

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Back, Empty, List, ListRow, Loading, Problem, Title } from "@/app/components/kit";
import { call, rs, shortDay } from "@/lib/orders";
import {
  gstOf,
  monthKey,
  monthName,
  saveFile,
  shiftMonth,
  sumTax,
  type GstHsn,
  type GstMonth,
  type GstSale,
  type Tax,
} from "@/lib/reports";

const SECTIONS: { key: GstSale["section"]; title: string; one: string; many: string; always?: boolean }[] = [
  { key: "registered", title: "Customers with a GST number", one: "invoice", many: "invoices", always: true },
  { key: "unregistered", title: "Customers without a GST number", one: "invoice", many: "invoices", always: true },
  { key: "credit_notes", title: "Credit notes", one: "credit note", many: "credit notes" },
  { key: "no_gst", title: "Sales without GST", one: "invoice", many: "invoices" },
  { key: "other", title: "Other sales", one: "invoice", many: "invoices" },
];
const FILES = [
  { key: "gst-excel", label: "Download Excel", name: (m: string) => `GST-${m}.xlsx` },
  { key: "gst-portal", label: "GST portal file", name: (m: string) => `GSTR-1-${m}.json` },
];

const Arrow = ({ d }: { d: string }) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={d} />
  </svg>
);

/** A total that opens to show what it is made of. */
function Opens({ title, sub, tax, children }: { title: string; sub: string; tax: Tax; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="w-full flex items-center gap-3 px-4 py-3 min-h-[68px] text-left hover:bg-[#E6EDEA]/[0.03]"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-base text-[#E6EDEA]">{title}</span>
          <span className="block text-sm text-[#9CAAA4]">{sub}</span>
        </span>
        <span className="text-right shrink-0">
          <span className="block ng-fig text-base text-[#E6EDEA]">{rs(tax.taxable)}</span>
          <span className="block ng-fig text-sm text-[#9CAAA4]">GST {rs(gstOf(tax))}</span>
        </span>
        <span className={`text-[#9CAAA4] transition-transform ${open ? "rotate-180" : ""}`}>
          <Arrow d="m7 10 5 5 5-5" />
        </span>
      </button>
      {open && <div className="bg-[#0F1512] divide-y divide-[#29352F] border-t border-[#29352F]">{children}</div>}
    </div>
  );
}

function Hsn({ title, rows }: { title: string; rows: GstHsn[] }) {
  if (!rows.length) return null;
  return (
    <>
      <h3 className="px-1 text-[15px] text-[#9CAAA4]">{title}</h3>
      <List>
        {rows.map((h) => (
          <ListRow
            key={`${h.hsn} ${h.rate} ${h.unit}`}
            title={`HSN ${h.hsn}`}
            sub={`${h.rate}% GST${h.qty ? ` · ${h.qty} ${h.unit.toLowerCase()}` : ""}`}
            right={rs(h.taxable)}
            under={`GST ${rs(gstOf(h))}`}
          />
        ))}
      </List>
    </>
  );
}

function Month({ data }: { data: Extract<GstMonth, { registered: true }> }) {
  const [saving, setSaving] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function save(file: (typeof FILES)[number]) {
    setSaving(file.key);
    setProblem(await saveFile(`/api/reports/${file.key}?month=${data.month}`, file.name(data.month)));
    setSaving(null);
  }

  return (
    <>
      <section className="ng-hero p-5">
        <table className="w-full text-[15px]">
          <thead>
            <tr>
              <th scope="col"><span className="sr-only">Tax</span></th>
              <th scope="col" className="!text-right !text-[13px] !normal-case !tracking-normal text-[#9CAAA4] pb-2">On sales</th>
              <th scope="col" className="!text-right !text-[13px] !normal-case !tracking-normal text-[#9CAAA4] pb-2">On purchases</th>
            </tr>
          </thead>
          <tbody className="ng-fig">
            {(["cgst", "sgst", "igst"] as const).map((tax) => (
              <tr key={tax} className="text-[#C9D5CF]">
                <th scope="row" className="text-left font-normal py-1">{tax.toUpperCase()}</th>
                <td className="text-right">{rs(data.sales_total[tax])}</td>
                <td className="text-right">{rs(data.purchases_total[tax])}</td>
              </tr>
            ))}
            <tr className="text-lg text-[#E6EDEA] font-medium">
              <th scope="row" className="text-left font-medium pt-2">Total GST</th>
              <td className="text-right pt-2">{rs(gstOf(data.sales_total))}</td>
              <td className="text-right pt-2">{rs(gstOf(data.purchases_total))}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <div className="grid grid-cols-2 gap-3">
        {FILES.map((f, i) => (
          <button
            key={f.key}
            type="button"
            disabled={!!saving}
            onClick={() => void save(f)}
            className={`ng-btn ${i ? "ng-btn-secondary" : "ng-btn-primary"}`}
          >
            {saving === f.key ? "Preparing…" : f.label}
          </button>
        ))}
      </div>
      <Problem>{problem}</Problem>

      <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">Sales</h2>
      <List>
        {SECTIONS.map((s) => {
          const rows = data.sales.filter((r) => r.section === s.key);
          if (!rows.length && !s.always) return null;
          return (
            <Opens key={s.key} title={s.title} sub={`${rows.length} ${rows.length === 1 ? s.one : s.many}`} tax={sumTax(rows)}>
              {rows.length === 0 && <p className="px-4 py-4 text-[15px] text-[#9CAAA4]">None this month.</p>}
              {rows.map((r) => (
                <ListRow
                  key={r.number}
                  href={r.order ? `/bills/${encodeURIComponent(r.order)}` : undefined}
                  title={r.party}
                  sub={`${shortDay(r.date)} · ${r.number}${r.credit_note && s.key !== "credit_notes" ? " · Credit note" : ""}`}
                  right={rs(r.taxable)}
                  under={`GST ${rs(gstOf(r))}`}
                />
              ))}
            </Opens>
          );
        })}
      </List>
      <p className="px-1 text-sm text-[#9CAAA4]">
        Amounts are before GST. Returns from customers without a GST number are already taken off their sales.
      </p>

      <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">Purchases</h2>
      <List>
        <Opens
          title="Supplier bills with GST"
          sub={`${data.purchases.length} ${data.purchases.length === 1 ? "bill" : "bills"}`}
          tax={data.purchases_total}
        >
          {data.purchases.length === 0 && <p className="px-4 py-4 text-[15px] text-[#9CAAA4]">None this month.</p>}
          {data.purchases.map((b) => (
            <ListRow
              key={b.name}
              href={`/purchases/${encodeURIComponent(b.name)}`}
              title={b.party}
              sub={`${shortDay(b.date)} · ${b.number}${b.entered.slice(0, 7) !== b.date.slice(0, 7) ? ` · Entered ${shortDay(b.entered)}` : ""}`}
              right={rs(b.taxable)}
              under={`GST ${rs(gstOf(b))}`}
            />
          ))}
        </Opens>
      </List>
      <p className="px-1 text-sm text-[#9CAAA4]">
        A bill counts in the month it was entered. GST on expenses such as transport or rent is not included.
      </p>

      {data.hsn.length > 0 && (
        <>
          <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">HSN summary</h2>
          <Hsn title="Customers with a GST number" rows={data.hsn.filter((h) => h.registered)} />
          <Hsn title="Customers without a GST number" rows={data.hsn.filter((h) => !h.registered)} />
        </>
      )}
    </>
  );
}

function Gst() {
  const now = monthKey(new Date());
  // Kept in the address, so coming back from an invoice returns to the same month.
  const asked = useSearchParams().get("month") ?? "";
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(asked) && asked <= now ? asked : shiftMonth(now, -1);
  const [found, setFound] = useState<{ month: string; data?: GstMonth; error?: string } | null>(null);

  useEffect(() => {
    let alive = true;
    void call<GstMonth>(`/api/reports/gst?month=${month}`).then((res) => {
      if (alive) setFound({ month, data: res.data, error: res.error });
    });
    return () => {
      alive = false;
    };
  }, [month]);

  const go = (by: number) => window.history.replaceState(null, "", `/reports/gst?month=${shiftMonth(month, by)}`);
  const { data, error } = found?.month === month ? found : {};
  const step = "grid place-items-center w-12 h-12 rounded-lg text-[#C9D5CF] hover:bg-[#E6EDEA]/[0.06] disabled:opacity-30";

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Back href="/reports" label="Reports" />
      <Title>GST for a month</Title>
      <div className="ng-card flex items-center justify-between p-1">
        <button type="button" className={step} aria-label="Previous month" onClick={() => go(-1)}>
          <Arrow d="M15 5l-7 7 7 7" />
        </button>
        <span className="text-[17px] font-medium text-[#E6EDEA]" aria-live="polite">{monthName(month)}</span>
        <button type="button" className={step} aria-label="Next month" disabled={month >= now} onClick={() => go(1)}>
          <Arrow d="M9 5l7 7-7 7" />
        </button>
      </div>
      <Problem>{error}</Problem>
      {!data && !error && <Loading />}
      {data && !data.registered && (
        <Empty title="No GST number">This business has no GST number, so there is no GST to report.</Empty>
      )}
      {data?.registered && <Month key={month} data={data} />}
    </div>
  );
}

export default function GstPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Gst />
    </Suspense>
  );
}
