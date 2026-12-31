"use client";

// Sales, bills — what was sold, newest first, and what is still unpaid.

import { useEffect, useState } from "react";
import Link from "next/link";
import Drafts from "@/app/components/Drafts";
import { Empty, List, ListRow, Loading, Problem, SALES, SearchBox, Segments, Title } from "@/app/components/kit";
import { call, matches, rs, shortDay } from "@/lib/orders";
import type { BillsOverview } from "@/lib/bills";
import { useRole } from "@/lib/role";

export default function BillsPage() {
  const [data, setData] = useState<BillsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const [unpaid, setUnpaid] = useState(false);
  const { sells } = useRole();

  useEffect(() => {
    let alive = true;
    void call<BillsOverview>("/api/bills/overview").then((res) => {
      if (!alive) return;
      if (res.data) setData(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  const shown = (data?.bills ?? []).filter(
    (b) => (!unpaid || b.balance > 0) && (!find.trim() || matches(`${b.customer_name} ${b.bill_no} ${b.earlier_number ?? ""}`, find.trim()))
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title>Sales</Title>
      <Segments items={SALES} on="/bills" />
      <Drafts kind="Invoice" />
      <Problem>{error}</Problem>
      {!data && !error && <Loading />}
      {data && data.bills.length === 0 && (
        <Empty
          title="No invoices yet"
          action={
            sells && <Link href="/bills/new" className="ng-btn ng-btn-primary">
              Create invoice
            </Link>
          }
        >
          Create an invoice to record a sale.
        </Empty>
      )}
      {data && data.bills.length > 0 && (
        <>
          <div className="grid grid-cols-2 gap-3">
            <div className="ng-card p-4">
              <div className="text-sm text-[#9CAAA4]">Sales this month</div>
              <div className="ng-fig text-[22px] text-[#E6EDEA] mt-0.5">{rs(data.month.billed)}</div>
            </div>
            <button
              type="button"
              aria-pressed={unpaid}
              onClick={() => setUnpaid(!unpaid)}
              className={`ng-card p-4 text-left ${unpaid ? "!shadow-[0_0_0_1.5px_#FBBF24]" : ""}`}
            >
              <div className="text-sm text-[#9CAAA4]">{unpaid ? "Showing unpaid" : "Unpaid"}</div>
              <div className="ng-fig text-[22px] text-[#FBBF24] mt-0.5">{rs(data.to_collect.amount)}</div>
            </button>
          </div>
          <SearchBox value={find} onChange={setFind} label="Customer name or invoice number" />
          {shown.length ? (
            <List>
              {shown.map((b) => (
                <ListRow
                  key={b.name}
                  href={`/${b.opening ? "opening" : "bills"}/${encodeURIComponent(b.name)}`}
                  mark={b.customer_name}
                  title={b.customer_name}
                  sub={`${shortDay(b.date)} · ${b.opening ? "Opening balance" : b.bill_no}`}
                  right={rs(b.total)}
                  under={b.cancelled ? "Cancelled" : b.balance <= 0 ? "Paid" : b.balance < b.total ? `${rs(b.balance)} due` : "Unpaid"}
                  tone={b.cancelled ? "muted" : b.balance > 0 ? "due" : "good"}
                />
              ))}
            </List>
          ) : (
            <p className="px-1 text-[15px] text-[#9CAAA4]">{unpaid && !find ? "No unpaid invoices." : "No matching invoices."}</p>
          )}
        </>
      )}
    </div>
  );
}
