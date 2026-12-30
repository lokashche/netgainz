"use client";

// Home — what the owner opens the phone to know: today, who owes me, whom I must
// pay, and what has to go out. Everything on it opens the thing itself.

import { useEffect, useState } from "react";
import Link from "next/link";
import { Empty, List, ListRow, Loading, Problem } from "@/app/components/kit";
import { call, day, rs } from "@/lib/orders";
import { billTitle, dueText, type Home } from "@/lib/parties";

function Block({ title, total, tone, href, children }: { title: string; total?: string; tone?: string; href: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2.5 min-w-0">
      <Link href={href} className="flex items-baseline justify-between gap-3 px-1 min-h-[32px]">
        <h2 className="text-[17px] font-medium text-[#E6EDEA]">{title}</h2>
        <span className="flex items-baseline gap-2">
          {total && <span className={`ng-fig text-lg font-medium ${tone ?? "text-[#E6EDEA]"}`}>{total}</span>}
          <span className="text-[#9CAAA4]" aria-hidden="true">›</span>
        </span>
      </Link>
      {children}
    </section>
  );
}

export default function HomePage() {
  const [data, setData] = useState<Home | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Home>("/api/parties/home").then((res) => {
      if (!alive) return;
      if (res.data) setData(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  if (error) return <Problem>{error}</Problem>;
  if (!data) return <Loading />;
  const { today, month, collect, pay, deliver } = data;
  const monthName = new Date().toLocaleDateString("en-IN", { month: "long" });

  return (
    <div className="flex flex-col gap-6 max-w-5xl mx-auto w-full">
      <section className="ng-hero p-5 flex flex-col gap-4">
        <div className="text-[15px] text-[#9CAAA4] truncate">{data.business}</div>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <div className="text-sm text-[#34D399]">Sales today</div>
            <div className="ng-fig text-[30px] sm:text-4xl leading-tight text-[#E6EDEA]">{rs(today.sold)}</div>
          </div>
          <div>
            <div className="text-sm text-[#9CAAA4]">Payments received</div>
            <div className="ng-fig text-[30px] sm:text-4xl leading-tight text-[#E6EDEA]">{rs(today.received)}</div>
          </div>
        </div>
        <div className="text-sm text-[#9CAAA4] border-t border-[#29352F] pt-3">
          {monthName}: sales <span className="ng-fig text-[#E6EDEA]">{rs(month.sold)}</span>, payments received{" "}
          <span className="ng-fig text-[#E6EDEA]">{rs(month.received)}</span>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 items-start">
        <Block title="Receivables" total={rs(collect.amount)} tone="text-[#FBBF24]" href="/customers">
          {collect.top.length ? (
            <List>
              {collect.top.map((c) => (
                <ListRow
                  key={c.name}
                  href={`/customers/${encodeURIComponent(c.name)}`}
                  mark={c.customer_name}
                  title={c.customer_name}
                  sub={c.oldest_unpaid ? `Oldest invoice: ${c.oldest_unpaid} ${c.oldest_unpaid === 1 ? "day" : "days"}` : "Invoiced today"}
                  right={rs(c.owed)}
                />
              ))}
            </List>
          ) : (
            <Empty title="No receivables">All invoices are paid.</Empty>
          )}
        </Block>

        {pay && (
          <Block title="Payables" total={rs(pay.amount)} href="/purchases">
            {pay.next.length ? (
              <List>
                {pay.next.map((b) => (
                  <ListRow
                    key={b.name}
                    href={`/purchases/${encodeURIComponent(b.name)}`}
                    mark={b.supplier_name}
                    title={b.supplier_name}
                    sub={billTitle(b)}
                    right={rs(b.balance)}
                    under={dueText(b.days_left)}
                    tone={b.days_left < 0 ? "late" : b.days_left <= 7 ? "due" : "muted"}
                  />
                ))}
              </List>
            ) : (
              <Empty title="No payables">Unpaid purchase bills appear here with their due dates.</Empty>
            )}
          </Block>
        )}

        {deliver.orders > 0 && (
          <Block title="Pending orders" total={String(deliver.orders)} href="/orders">
            <List>
              {deliver.next.map((o) => (
                <ListRow
                  key={o.name}
                  href={`/bills/${encodeURIComponent(o.name)}`}
                  mark={o.customer_name}
                  title={o.customer_name}
                  sub={o.items_text}
                  right={day(o.promised_on)}
                  under={o.balance > 0 ? `${rs(o.balance)} due` : "Paid"}
                  tone={o.balance > 0 ? "due" : "good"}
                />
              ))}
            </List>
          </Block>
        )}
      </div>
    </div>
  );
}
