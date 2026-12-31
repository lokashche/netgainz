"use client";

// Reports — how the month is going, what is owed and held today, and a way into each report.

import Link from "next/link";
import { useEffect, useState } from "react";
import { Figures } from "@/app/components/Figures";
import { List, ListRow, Problem, Title } from "@/app/components/kit";
import { NOT_ALLOWED } from "@/lib/frappe";
import { call, rs } from "@/lib/orders";
import { costLines, iso, monthEnd, monthOf, REPORTS, UNSTOCKED, type Overview, type Profit } from "@/lib/reports";
import { useRole } from "@/lib/role";
import { useBranches } from "@/lib/useBranches";

const chevron = <span className="text-[#9CAAA4]">›</span>;
const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

const Heading = ({ children }: { children: React.ReactNode }) => (
  <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">{children}</h2>
);

function ProfitCard({ profit }: { profit: Profit }) {
  const { totals, periods } = profit;
  const today = iso(new Date());
  return (
    <section className="ng-hero relative p-5 flex flex-col gap-3 hover:brightness-110 transition">
      <h2 className="text-[17px] font-medium text-[#E6EDEA]">
        <Link href="/reports/profit_and_loss" className="flex justify-between after:absolute after:inset-0">
          Profit &amp; Loss <span aria-hidden="true">{chevron}</span>
        </Link>
      </h2>
      <Figures
        bare
        compared
        name="Profit & Loss"
        heads={periods.map((p) => monthOf(p.start))}
        rows={[
          { label: "Sales", amounts: totals.sales },
          ...costLines(profit).map(({ label, amounts }) => ({ label, amounts })),
          { label: "Gross profit", amounts: totals.gross, look: "total" },
          ...(totals.other_income.some(Boolean) ? [{ label: "Other income", amounts: totals.other_income }] : []),
          { label: "Expenses", amounts: totals.expenses },
          { label: "Net profit", amounts: totals.net, look: "result" as const },
        ]}
      />
      <p className="text-sm text-[#9CAAA4]">
        {today < monthEnd(today) && `${monthOf(today)} is up to today. `}GST on sales and purchases is not included.
        {profit.has_unstocked && ` ${UNSTOCKED}`}
      </p>
    </section>
  );
}

export default function PropsReports() {
  const { books } = useRole();
  const { multi } = useBranches();
  const [found, setFound] = useState<{ data?: Overview; error?: string }>({});
  const [tries, setTries] = useState(0);

  useEffect(() => {
    if (!books) return;
    let alive = true;
    void call<Overview>("/api/reports/overview").then((res) => {
      if (alive) setFound({ data: res.data, error: res.error });
    });
    return () => {
      alive = false;
    };
  }, [books, tries]);

  if (!books) return <Problem>{NOT_ALLOWED}</Problem>;
  const { data, error } = found;
  const figure = (amount?: number) =>
    amount === undefined ? (error ? chevron : <span className="text-[#9CAAA4]">…</span>) : rs(amount);
  const link = (key: string) => {
    const r = REPORTS.find((x) => x.key === key)!;
    return <ListRow href={`/reports/${key}`} title={r.label} sub={r.what} right={chevron} />;
  };

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title>Reports</Title>
      {multi && <p className="px-1 -mt-2 text-sm text-[#9CAAA4]">Reports cover all branches.</p>}
      {data ? (
        <ProfitCard profit={data.profit} />
      ) : error ? (
        <section className="flex flex-col gap-3">
          <Problem>The figures could not be loaded.</Problem>
          <button
            type="button"
            className="ng-btn ng-btn-secondary self-start"
            onClick={() => {
              setFound({});
              setTries(tries + 1);
            }}
          >
            Try again
          </button>
          <List>{link("profit_and_loss")}</List>
        </section>
      ) : (
        <div className="ng-card animate-pulse h-[268px]" aria-label="Loading" />
      )}

      <Heading>Balances today</Heading>
      <List>
        <ListRow
          href="/reports/receivables"
          title="Receivables"
          sub={data ? `From ${count(data.receivables.customers, "customer", "customers")}` : "From customers"}
          right={figure(data?.receivables.amount)}
        />
        <ListRow
          href="/purchases"
          title="Payables"
          sub={data ? `On ${count(data.payables.bills, "bill", "bills")}` : "To suppliers"}
          right={figure(data?.payables.amount)}
        />
        <ListRow href="/reports/cash_book" title="Cash Book" sub="Cash in hand" right={figure(data?.cash)} />
        <ListRow href="/reports/bank_book" title="Bank Book" sub="As recorded in this app" right={figure(data?.bank)} />
        <ListRow href="/goods" title="Stock" sub="At cost" right={figure(data?.stock)} />
      </List>

      <Heading>GST</Heading>
      <List>
        <ListRow href="/reports/gst" title="GST for a month" sub="Sales, purchases and HSN summary" right={chevron} />
      </List>

      <Heading>Accounts</Heading>
      <List>
        {link("balance_sheet")}
        {link("cash_flow")}
        {link("general_ledger")}
        <ListRow href="/reports/pack" title="Reports for your accountant" sub="One Excel file" right={chevron} />
      </List>
    </div>
  );
}
