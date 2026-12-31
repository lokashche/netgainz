"use client";

// One report from the accounts, drawn for a phone, or the accountant's Excel file.

import { Suspense, useEffect, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { Figures, Notes, type FigureRow } from "@/app/components/Figures";
import { Back, Choices, Empty, List, ListRow, Loading, More, Problem, STEP, Sum, Title } from "@/app/components/kit";
import { call, rs, shortDay } from "@/lib/orders";
import {
  accountName,
  ageName,
  balanceName,
  bookName,
  cashLine,
  costLines,
  entryName,
  iso,
  isDay,
  monthEnd,
  monthOf,
  periods,
  REPORTS,
  saveFile,
  UNSTOCKED,
  yearStart,
  type BalanceLine,
  type Balances,
  type Book,
  type BookRow,
  type CashFlow,
  type Period,
  type Profit,
  type ProfitLine,
  type Receivables,
} from "@/lib/reports";

const num = (v: unknown) => Number(v ?? 0) || 0;

function ProfitAndLoss({ data, period }: { data: Profit; period: Period }) {
  const { periods, totals } = data;
  const today = iso(new Date());
  const compared = periods.length > 1;
  const open = (id: string) =>
    `/reports/entries?${new URLSearchParams({ account: id, start: periods[periods.length - 1].start, ...period })}`;
  const line = (a: ProfitLine): FigureRow => ({ label: accountName(a.account), amounts: a.amounts, href: open(a.id) });
  /** The accounts in a group, with their total when there is more than one. */
  const group = (key: ProfitLine["group"], label: string, total: string): FigureRow[] => {
    const lines = data.accounts.filter((a) => a.group === key);
    if (!lines.length) return [{ label, amounts: totals[key] }];
    return [...lines.map(line), ...(lines.length > 1 ? [{ label: total, amounts: totals[key], look: "total" as const }] : [])];
  };
  return (
    <>
      <Figures
        compared
        name="Profit & Loss"
        heads={compared ? periods.map((p) => monthOf(p.start)) : undefined}
        rows={[
          ...group("sales", "Sales", "Total sales"),
          ...costLines(data).map(({ id, ...line }) => ({ ...line, href: id && open(id) })),
          { label: "Gross profit", amounts: totals.gross, look: "result" },
          ...(totals.other_income.some(Boolean)
            ? [{ label: "Other income" }, ...group("other_income", "", "Total other income")]
            : []),
          { label: "Expenses" },
          ...group("expenses", "Total expenses", "Total expenses"),
          { label: "Net profit", amounts: totals.net, look: "result" },
        ]}
      />
      <Notes>
        {compared && period.to === today && today < monthEnd(today) && `${monthOf(today)} is up to today. `}
        GST on sales and purchases is not included. Returned items are taken off sales in the month they came back.
        {data.has_unstocked && ` ${UNSTOCKED}`}
      </Notes>
    </>
  );
}

function BalanceSheet({ data, on }: { data: Balances; on: string }) {
  const lines = (rows: BalanceLine[]) =>
    rows.map((a) => ({
      label: balanceName(a.account),
      amounts: [a.amount],
      href: a.opens ? `/reports/${a.opens}?from=${on.slice(0, 8)}01&to=${on}` : undefined,
    }));
  return (
    <>
      <Figures
        name="Balance Sheet"
        rows={[
          { label: "Assets" },
          ...lines(data.assets),
          { label: "Total assets", amounts: [data.total_assets], look: "result" },
          { label: "Liabilities" },
          ...lines(data.liabilities),
          { label: "Total liabilities", amounts: [data.total_liabilities], look: "total" },
          { label: "Capital" },
          ...lines(data.capital),
          { label: "Net profit, all months to date", amounts: [data.profit] },
          { label: "Total capital", amounts: [data.total_capital], look: "total" },
          { label: "Total capital and liabilities", amounts: [data.total_both], look: "result" },
        ]}
      />
      <Notes>
        GST on purchases is set off against GST on sales in the GST return.
        {data.has_opening && " The Excel file shows opening capital as a minus under assets, so its totals are different."}
      </Notes>
    </>
  );
}

/** What the accounts call net profit in the Cash Flow. */
const PROFIT = "Profit for the year";

function CashFlowView({ data }: { data: CashFlow }) {
  const changes = data.lines.filter((l) => l.line !== PROFIT);
  return (
    <>
      <Figures
        name="Cash Flow"
        rows={[
          { label: "Opening cash and bank", amounts: [data.opening], look: "total" },
          { label: "Net profit", amounts: [data.lines.find((l) => l.line === PROFIT)?.amount ?? 0] },
          ...(changes.length ? [{ label: "Cash effect of changes in balances" }] : []),
          ...changes.map((l) => ({ label: cashLine(l.line), amounts: [l.amount] })),
          { label: "Net change in cash and bank", amounts: [data.net], look: "result" },
          { label: "Closing cash and bank", amounts: [data.closing], look: "total" },
        ]}
      />
      <Notes>A minus reduces cash and bank.</Notes>
    </>
  );
}

function ReceivablesByAge({ data }: { data: Receivables }) {
  const [shown, setShown] = useState(STEP);
  const open = (customer: string) => `/customers/${encodeURIComponent(customer)}`;
  return (
    <>
      <dl className="ng-hero p-5 flex flex-col gap-2">
        {data.ages.map((a) => (
          <Sum key={String(a.up_to)} label={ageName(a.up_to)} value={rs(a.amount)} />
        ))}
        <Sum strong label="Total receivables" value={rs(data.total)} />
        {data.held > 0 && (
          <>
            <Sum label="Advances and credit notes" value={rs(-data.held)} />
            <Sum strong label="Receivables, less advances" value={rs(data.net)} />
          </>
        )}
      </dl>
      {data.unpaid.length > 0 && (
        <List>
          {data.unpaid.slice(0, shown).map((r, i) => (
            <ListRow
              key={i}
              href={open(r.customer)}
              mark={r.customer_name}
              title={r.customer_name}
              sub={r.number}
              right={rs(r.amount)}
              under={r.overdue ? `${r.overdue} ${r.overdue === 1 ? "day" : "days"} overdue` : `Due ${shortDay(r.due)}`}
              tone={r.overdue ? "due" : "muted"}
            />
          ))}
        </List>
      )}
      <More shown={shown} all={data.unpaid.length} onMore={() => setShown(shown + STEP)} />
      {data.credits.length > 0 && (
        <>
          <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">Advances and credit notes</h2>
          <List>
            {data.credits.map((r, i) => (
              <ListRow
                key={i}
                href={open(r.customer)}
                mark={r.customer_name}
                title={r.customer_name}
                sub={r.advance ? `Advance · ${shortDay(r.date)}` : `Credit note ${r.number} · ${shortDay(r.date)}`}
                right={rs(r.amount)}
              />
            ))}
          </List>
        </>
      )}
    </>
  );
}

/** Cash or bank: what came in, what went out, and what was left after each. */
function MoneyBook({ rows, cash }: { rows: BookRow[]; cash: boolean }) {
  const [shown, setShown] = useState(STEP);
  const lines = rows.filter((r) => r.voucher_no);
  const summary = (name: string) => rows.find((r) => !r.voucher_no && String(r.account).startsWith(name));
  const total = summary("Total");
  const closing = num(summary("Closing")?.balance);
  return (
    <>
      <dl className="ng-hero p-5 flex flex-col gap-2">
        <Sum label="Opening balance" value={rs(num(summary("Opening")?.balance))} />
        <Sum label="Received" value={rs(num(total?.debit))} tone="text-[#34D399]" />
        <Sum label="Paid" value={rs(num(total?.credit))} />
        <Sum strong label="Closing balance" value={rs(closing)} />
      </dl>
      {cash && closing < 0 && (
        <Notes>Cash in hand cannot be below zero. Check for cash received that was not entered.</Notes>
      )}
      {lines.length > 0 && (
        <List>
          {lines.slice(0, shown).map((r, i) => {
            const into = num(r.debit) >= num(r.credit);
            return (
              <ListRow
                key={i}
                title={(r._against ?? "").split(", ").map(bookName).filter(Boolean).join(", ") || entryName(r.voucher_type)}
                sub={`${shortDay(String(r.posting_date))} · ${into ? "Received" : "Paid"}`}
                right={
                  <span className={into ? "text-[#34D399]" : ""}>
                    {into ? "+" : "−"}
                    {rs(Math.abs(num(r.debit) - num(r.credit)))}
                  </span>
                }
                under={`Balance ${rs(num(r.balance))}`}
              />
            );
          })}
        </List>
      )}
      <More shown={shown} all={lines.length} onMore={() => setShown(shown + STEP)} />
    </>
  );
}

/** Every entry, its two sides together. */
function DayBook({ rows }: { rows: BookRow[] }) {
  const [shown, setShown] = useState(STEP);
  const entries = new Map<string, BookRow[]>();
  for (const r of rows) {
    if (!r.voucher_no) continue;
    const key = `${r.posting_date} ${r.voucher_no}`;
    entries.set(key, [...(entries.get(key) ?? []), r]);
  }
  const all = [...entries.entries()];
  return (
    <>
      {all.slice(0, shown).map(([key, lines]) => (
        <section key={key} className="ng-card px-4 py-3">
          <h2 className="text-[15px] font-medium text-[#E6EDEA]">
            {entryName(lines[0].voucher_type)} {lines[0].voucher_no}
          </h2>
          <p className="text-sm text-[#9CAAA4]">
            {[shortDay(String(lines[0].posting_date)), lines.find((l) => l.party)?.party].filter(Boolean).join(" · ")}
          </p>
          <div className="mt-2">
            <Figures
              bare
              name="Debit and credit"
              heads={["Debit", "Credit"]}
              rows={[...lines]
                .sort((a, b) => num(b.debit) - num(a.debit))
                .map((l) => ({ label: bookName(l.account), amounts: [num(l.debit) || null, num(l.credit) || null] }))}
            />
          </div>
        </section>
      ))}
      <More shown={shown} all={all.length} onMore={() => setShown(shown + STEP)} />
    </>
  );
}

/** Where a report's figures come from. */
function source(key: string, { from, to }: Period, compare: boolean): string {
  if (key === "balance_sheet" || key === "receivables") return `/api/reports/${key}?on=${to}`;
  if (key === "profit_and_loss") return `/api/reports/${key}?start=${from}&end=${to}${compare ? "&compare=1" : ""}`;
  if (key === "cash_flow") return `/api/reports/${key}?start=${from}&end=${to}`;
  return `/api/reports/books?report=${key}&start=${from}&end=${to}&periodicity=Yearly`;
}

function View({ report, data, period }: { report: string; data: unknown; period: Period }) {
  switch (report) {
    case "profit_and_loss":
      return <ProfitAndLoss data={data as Profit} period={period} />;
    case "balance_sheet":
      return <BalanceSheet data={data as Balances} on={period.to} />;
    case "cash_flow":
      return <CashFlowView data={data as CashFlow} />;
    case "receivables":
      return <ReceivablesByAge data={data as Receivables} />;
  }
  const { rows } = data as Book;
  return report === "general_ledger" ? <DayBook rows={rows} /> : <MoneyBook rows={rows} cash={report === "cash_book"} />;
}

function isEmpty(report: string, data: unknown): boolean {
  switch (report) {
    case "profit_and_loss":
      return !(data as Profit).accounts.length;
    case "balance_sheet": {
      const { assets, liabilities, capital } = data as Balances;
      return !assets.length && !liabilities.length && !capital.length;
    }
    case "cash_flow": {
      const { lines, opening } = data as CashFlow;
      return !lines.length && !opening;
    }
    case "receivables":
      return !(data as Receivables).unpaid.length && !(data as Receivables).credits.length;
    case "general_ledger":
      return !(data as Book).rows.some((r) => r.voucher_no);
  }
  return !(data as Book).rows.length;
}

function Report() {
  const key = useParams<{ report: string }>().report;
  const asked = useSearchParams();
  const pack = key === "pack";
  const info = REPORTS.find((r) => r.key === key);
  const [choices] = useState(() => periods());
  const [found, setFound] = useState<{ path: string; data?: unknown; error?: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // The dates are kept in the address, so coming back from an entry returns to the same ones.
  const usual = choices[pack ? 1 : 0].period;
  const read = (name: "from" | "to") => {
    const text = asked.get(name);
    return text === null ? usual[name] : isDay(text) ? text : "";
  };
  const to = read("to");
  const period: Period = { from: info?.asOn ? to && yearStart(to) : read("from"), to };
  const go = (next: Period) => {
    setProblem(null);
    window.history.replaceState(null, "", `/reports/${key}?from=${next.from}&to=${next.to}`);
  };

  const picked = choices.find((c) => c.period.from === period.from && c.period.to === to)?.key ?? null;
  const wrong =
    !period.from || !to ? "Select the dates." : period.from > to ? "The From date is after the To date." : null;
  const path = info && !wrong ? source(key, period, picked === "month" || picked === "last") : null;

  useEffect(() => {
    if (!path) return;
    let alive = true;
    void call<unknown>(path).then((res) => {
      if (alive) setFound({ path, data: res.data, error: res.error });
    });
    return () => {
      alive = false;
    };
  }, [path]);

  if (!info && !pack) {
    return (
      <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
        <Back href="/reports" label="Reports" />
        <Problem>Report not found.</Problem>
      </div>
    );
  }

  const { data, error } = path && found?.path === path ? found : {};
  const dates = `${period.from}-to-${to}`;

  async function save() {
    setSaving(true);
    setProblem(
      pack
        ? await saveFile(`/api/reports/pack?start=${period.from}&end=${to}`, `accounts-${dates}.xlsx`)
        : await saveFile(
            `/api/financial-reports/csv?whole=1&report=${key}&from=${period.from}&to=${to}&periodicity=${key === "cash_flow" ? "Monthly" : "Yearly"}`,
            `${key.replaceAll("_", "-")}-${info?.asOn ? to : dates}.csv`
          )
    );
    setSaving(false);
  }

  const date = (label: string, value: string, set: (v: string) => void) => (
    <label className="min-w-0">
      <span className="ng-label">{label}</span>
      <input type="date" className="ng-input" value={value} max={iso(new Date())} onChange={(e) => set(e.target.value)} />
    </label>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Back href="/reports" label="Reports" />
      <Title>{pack ? "Reports for your accountant" : info!.label}</Title>
      {info?.asOn ? (
        date("As on", to, (v) => go({ from: "", to: v }))
      ) : (
        <>
          <Choices
            label="Period"
            items={choices}
            on={picked}
            onPick={(k) => go(choices.find((c) => c.key === k)!.period)}
          />
          <div className="grid grid-cols-2 gap-3">
            {date("From", period.from, (v) => go({ from: v, to }))}
            {date("To", to, (v) => go({ from: period.from, to: v }))}
          </div>
        </>
      )}
      <Problem>{wrong}</Problem>

      {pack && (
        <>
          <p className="px-1 text-[15px] text-[#9CAAA4]">
            One Excel file with Profit &amp; Loss, Balance Sheet, Cash Flow, Trial Balance and Day Book for these dates.
          </p>
          <button type="button" className="ng-btn ng-btn-primary" disabled={saving || !!wrong} onClick={() => void save()}>
            {saving ? "Preparing…" : "Download Excel"}
          </button>
        </>
      )}
      {path && (
        <>
          <Problem>{error}</Problem>
          {!data && !error && <Loading />}
          {!!data && isEmpty(key, data) && (
            <Empty title={key === "receivables" ? "No receivables" : "No entries for these dates"}>
              {key === "receivables" ? "All invoices are paid." : "Select other dates."}
            </Empty>
          )}
          {!!data && !isEmpty(key, data) && (
            <>
              <View key={path} report={key} data={data} period={period} />
              <button type="button" className="ng-btn ng-btn-secondary" disabled={saving} onClick={() => void save()}>
                {saving ? "Preparing…" : "Download Excel"}
              </button>
            </>
          )}
        </>
      )}
      <Problem>{problem}</Problem>
    </div>
  );
}

export default function ReportPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Report />
    </Suspense>
  );
}
