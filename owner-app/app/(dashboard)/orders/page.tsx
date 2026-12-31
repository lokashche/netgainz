"use client";

// Sales, orders — promised to a customer and not handed over yet, soonest first.

import { useEffect, useState } from "react";
import Link from "next/link";
import Drafts from "@/app/components/Drafts";
import { Empty, List, ListRow, Loading, Problem, SALES, Segments, Title } from "@/app/components/kit";
import { call, day, rs, type OrderList } from "@/lib/orders";
import { useRole } from "@/lib/role";

export default function OrdersPage() {
  const [list, setList] = useState<OrderList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { sells } = useRole();

  useEffect(() => {
    let alive = true;
    void call<OrderList>("/api/orders/list").then((res) => {
      if (!alive) return;
      if (res.data) setList(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  const open = (list?.orders ?? []).filter((o) => o.status === "Confirmed");
  const cancelled = (list?.orders ?? []).filter((o) => o.status === "Cancelled");
  const add = sells && (
    <Link href="/orders/new" className="ng-btn ng-btn-primary shrink-0">
      + New order
    </Link>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={open.length > 0 && add}>Sales</Title>
      <Segments items={SALES} on="/orders" />
      <Drafts kind="Order" />
      <Problem>{error}</Problem>
      {!list && !error && <Loading />}
      {open.length > 0 && (
        <List>
          {open.map((o) => (
            <ListRow
              key={o.name}
              href={`/bills/${encodeURIComponent(o.name)}`}
              mark={o.customer_name}
              title={o.customer_name}
              sub={`${day(o.promised_on)} · ${o.items_text}`}
              right={rs(o.total)}
              under={o.balance > 0 ? `${rs(o.balance)} due` : "Paid"}
              tone={o.balance > 0 ? "due" : "good"}
            />
          ))}
        </List>
      )}
      {list && open.length === 0 && (
        <Empty title="No pending orders" action={add}>
          Create an order for items to be delivered later. Stock is reserved for the customer.
        </Empty>
      )}
      {cancelled.length > 0 && (
        <details>
          <summary className="px-1 min-h-[48px] flex items-center text-[15px] text-[#C9D5CF] cursor-pointer">
            Cancelled orders ({cancelled.length})
          </summary>
          <List>
            {cancelled.map((o) => (
              <ListRow
                key={o.name}
                href={`/bills/${encodeURIComponent(o.name)}`}
                mark={o.customer_name}
                title={o.customer_name}
                sub={o.items_text}
                right={rs(o.total)}
                under="Cancelled"
                tone="muted"
              />
            ))}
          </List>
        </details>
      )}
    </div>
  );
}
