"use client";

// Sales, orders — promised to a customer and not handed over yet, soonest first.

import { useEffect, useState } from "react";
import Link from "next/link";
import { Empty, List, ListRow, Loading, Problem, SALES, Segments, Title } from "@/app/components/kit";
import { call, day, rs, type OrderList } from "@/lib/orders";

export default function OrdersPage() {
  const [list, setList] = useState<OrderList | null>(null);
  const [error, setError] = useState<string | null>(null);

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
  const add = (
    <Link href="/orders/new" className="ng-btn ng-btn-primary shrink-0">
      + New order
    </Link>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={open.length > 0 && add}>Sales</Title>
      <Segments items={SALES} on="/orders" />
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
              under={o.balance > 0 ? `${rs(o.balance)} left` : "Paid"}
              tone={o.balance > 0 ? "due" : "good"}
            />
          ))}
        </List>
      )}
      {list && open.length === 0 && (
        <Empty title="Nothing waiting to go out" action={add}>
          Take an order when the goods are needed later. The pieces are kept for that customer.
        </Empty>
      )}
    </div>
  );
}
