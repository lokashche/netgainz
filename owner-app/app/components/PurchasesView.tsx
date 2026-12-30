"use client";

// Purchases — what was bought, whom to pay, and by when.

import { useCallback, useEffect, useState } from "react";
import PartySheet from "@/app/components/PartySheet";
import Link from "next/link";
import { Choices, Empty, List, ListRow, Loading, Problem, Title } from "@/app/components/kit";
import { call, rs, shortDay } from "@/lib/orders";
import { billTitle, dueText, type Purchases } from "@/lib/parties";
import { useRole } from "@/lib/role";

const VIEWS = [
  { key: "pay", label: "Unpaid" },
  { key: "bills", label: "All bills" },
  { key: "suppliers", label: "Suppliers" },
] as const;

export default function PurchasesView({ start = "pay" }: { start?: (typeof VIEWS)[number]["key"] }) {
  const [data, setData] = useState<Purchases | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<(typeof VIEWS)[number]["key"]>(start);

  const [adding, setAdding] = useState(false);
  const { buys } = useRole();

  const load = useCallback(async () => {
    const res = await call<Purchases>("/api/parties/purchases");
    if (res.data) setData(res.data);
    else setError(res.error);
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const close = useCallback(() => setAdding(false), []);

  const unpaid = (data?.bills ?? [])
    .filter((b) => b.balance > 0)
    .sort((a, b) => a.due_date.localeCompare(b.due_date));
  const bills = view === "pay" ? unpaid : (data?.bills ?? []);
  const any = !!(data?.bills.length || data?.suppliers.length);
  const add = !buys ? null : view === "suppliers" && (any || start === "suppliers") ? (
    <button type="button" className="ng-btn ng-btn-primary shrink-0" onClick={() => setAdding(true)}>
      + Add supplier
    </button>
  ) : (
    <Link href="/purchases/new" className="ng-btn ng-btn-primary shrink-0">
      + New bill
    </Link>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={any && add}>Purchases</Title>
      <Problem>{error}</Problem>
      {!data && !error && <Loading />}
      {data && !any && (
        <Empty title="No purchase bills yet" action={add}>
          Enter a supplier&apos;s bill to add items to stock and track the due date.
        </Empty>
      )}
      {data && any && (
        <>
          <section className="ng-hero p-5">
            <div className="text-sm text-[#9CAAA4]">Total payables</div>
            <div className="ng-fig text-[30px] leading-tight text-[#E6EDEA]">{rs(data.owed)}</div>
            {unpaid[0] && (
              <div className="text-sm text-[#9CAAA4] mt-1">
                Next due: {unpaid[0].supplier_name}, {rs(unpaid[0].balance)} on {shortDay(unpaid[0].due_date)}
              </div>
            )}
          </section>
          <Choices items={VIEWS} on={view} onPick={setView} label="View" />
          {view === "suppliers" ? (
            <List>
              {data.suppliers.map((s) => (
                <ListRow
                  key={s.name}
                  href={`/suppliers/${encodeURIComponent(s.name)}`}
                  mark={s.supplier_name}
                  title={s.supplier_name}
                  sub={s.bills ? `${s.bills} ${s.bills === 1 ? "bill" : "bills"}` : (s.phone ?? "No bills yet")}
                  right={s.bills ? rs(s.owed) : undefined}
                  under={s.owed > 0 ? "Balance due" : s.bills ? "Paid" : undefined}
                  tone={s.owed > 0 ? "due" : "good"}
                />
              ))}
            </List>
          ) : bills.length ? (
            <List>
              {bills.map((b) => (
                <ListRow
                  key={b.name}
                  href={`/purchases/${encodeURIComponent(b.name)}`}
                  mark={b.supplier_name}
                  title={b.supplier_name}
                  sub={`${shortDay(b.date)} · ${billTitle(b)}`}
                  right={rs(view === "pay" ? b.balance : b.total)}
                  under={b.cancelled ? "Cancelled" : b.balance > 0 ? dueText(b.days_left) : "Paid"}
                  tone={b.cancelled ? "muted" : b.balance <= 0 ? "good" : b.days_left < 0 ? "late" : b.days_left <= 7 ? "due" : "muted"}
                />
              ))}
            </List>
          ) : (
            <p className="px-1 text-[15px] text-[#9CAAA4]">No unpaid bills.</p>
          )}
        </>
      )}
      {adding && (
        <PartySheet
          kind="supplier"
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
