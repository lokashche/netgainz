"use client";

// Everyone sold to, who owes most first. A props shop shows it inside Sales.

import { useCallback, useEffect, useState } from "react";
import PartySheet from "@/app/components/PartySheet";
import { Empty, List, ListRow, Loading, Problem, SALES, SearchBox, Segments, Title } from "@/app/components/kit";
import { call, matches, rs, shortDay } from "@/lib/orders";
import type { CustomerRow } from "@/lib/parties";
import { useRole } from "@/lib/role";

export default function CustomersView({ inSales }: { inSales: boolean }) {
  const [data, setData] = useState<{ owed: number; customers: CustomerRow[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [find, setFind] = useState("");

  const [adding, setAdding] = useState(false);
  const { sells } = useRole();

  const load = useCallback(async () => {
    const res = await call<{ owed: number; customers: CustomerRow[] }>("/api/parties/customers");
    if (res.data) setData(res.data);
    else setError(res.error);
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const close = useCallback(() => setAdding(false), []);
  const add = sells && (
    <button type="button" className="ng-btn ng-btn-primary shrink-0" onClick={() => setAdding(true)}>
      + Add customer
    </button>
  );

  const shown = (data?.customers ?? []).filter(
    (c) => !find.trim() || matches(`${c.customer_name} ${c.phone ?? ""}`, find.trim())
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={!!data?.customers.length && add}>{inSales ? "Sales" : "Customers"}</Title>
      {inSales && <Segments items={SALES} on="/customers" />}
      <Problem>{error}</Problem>
      {!data && !error && <Loading />}
      {data && data.customers.length === 0 && (
        <Empty title="No customers yet" action={add}>
          Add customers to select them when billing.
        </Empty>
      )}
      {data && data.customers.length > 0 && (
        <>
          <div className="ng-card p-4 flex items-baseline justify-between gap-3">
            <span className="text-[15px] text-[#9CAAA4]">Total receivables</span>
            <span className="ng-fig text-[22px] text-[#FBBF24]">{rs(data.owed)}</span>
          </div>
          <SearchBox value={find} onChange={setFind} label="Name or phone" />
          <List>
            {shown.map((c) => (
              <ListRow
                key={c.name}
                href={`/customers/${encodeURIComponent(c.name)}`}
                mark={c.customer_name}
                title={c.customer_name}
                sub={c.last ? `${c.bills} ${c.bills === 1 ? "invoice" : "invoices"} · last ${shortDay(c.last)}` : (c.phone ?? "No invoices yet")}
                right={c.last || c.owed > 0 ? rs(c.owed > 0 ? c.owed : c.billed) : undefined}
                under={c.owed > 0 ? "Balance due" : c.last ? "Paid" : undefined}
                tone={c.owed > 0 ? "due" : "good"}
              />
            ))}
          </List>
          {!shown.length && <p className="px-1 text-[15px] text-[#9CAAA4]">No matching customers.</p>}
        </>
      )}
      {adding && (
        <PartySheet
          kind="customer"
          onClose={close}
          onDone={() => {
            setAdding(false);
            void load();
          }}
        />
      )}
    </div>
  );
}
