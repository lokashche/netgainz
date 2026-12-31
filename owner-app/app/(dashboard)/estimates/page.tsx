"use client";

// Sales, estimates — prices given to customers, the ones still open first.

import { useEffect, useState } from "react";
import Link from "next/link";
import Drafts from "@/app/components/Drafts";
import { Empty, List, ListRow, Loading, Problem, SALES, SearchBox, Segments, Title } from "@/app/components/kit";
import type { EstimateRow } from "@/lib/estimates";
import { call, matches, rs, shortDay } from "@/lib/orders";
import { useRole } from "@/lib/role";

function Row({ e }: { e: EstimateRow }) {
  return (
    <ListRow
      href={`/estimates/${encodeURIComponent(e.name)}`}
      mark={e.customer_name}
      title={e.customer_name}
      sub={`${shortDay(e.date)} · ${e.number}`}
      right={rs(e.total)}
      under={e.expired ? "Expired" : e.status}
      tone={e.expired ? "late" : e.status === "Open" ? "due" : e.status === "Converted" ? "good" : "muted"}
    />
  );
}

export default function EstimatesPage() {
  const [list, setList] = useState<EstimateRow[] | null>(null);
  const [find, setFind] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { sells } = useRole();

  useEffect(() => {
    let alive = true;
    void call<EstimateRow[]>("/api/estimates/list").then((res) => {
      if (!alive) return;
      if (res.data) setList(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  const shown = (list ?? []).filter((e) => !find.trim() || matches(`${e.customer_name} ${e.number}`, find.trim()));
  const open = shown.filter((e) => e.status === "Open");
  const past = shown.filter((e) => e.status !== "Open");
  const add = sells && (
    <Link href="/estimates/new" className="ng-btn ng-btn-primary shrink-0">
      + New estimate
    </Link>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={!!list?.length && add}>Sales</Title>
      <Segments items={SALES} on="/estimates" />
      <Drafts kind="Estimate" />
      <Problem>{error}</Problem>
      {!list && !error && <Loading />}
      {list?.length === 0 && (
        <Empty title="No estimates yet" action={add}>
          Create an estimate to give a customer a price. When they agree, convert it to an order or invoice.
        </Empty>
      )}
      {!!list?.length && (
        <>
          <SearchBox value={find} onChange={setFind} label="Customer name or estimate number" />
          {open.length > 0 && (
            <List>
              {open.map((e) => (
                <Row key={e.name} e={e} />
              ))}
            </List>
          )}
          {past.length > 0 && (
            <section>
              <h2 className="text-sm text-[#9CAAA4] px-1 mb-2">Converted and closed</h2>
              <List>
                {past.map((e) => (
                  <Row key={e.name} e={e} />
                ))}
              </List>
            </section>
          )}
          {!shown.length && <p className="px-1 text-[15px] text-[#9CAAA4]">No matching estimates.</p>}
        </>
      )}
    </div>
  );
}
