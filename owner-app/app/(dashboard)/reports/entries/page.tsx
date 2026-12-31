"use client";

// The entries behind one amount in the Profit & Loss, each opening its invoice or bill.

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Back, Empty, List, ListRow, Loading, More, Problem, STEP, Sum, Title } from "@/app/components/kit";
import { call, rs, shortDay } from "@/lib/orders";
import { accountName, entryName, isDay, monthName, type Entries } from "@/lib/reports";

const fullDay = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

function EntriesBehind() {
  const asked = useSearchParams();
  const [found, setFound] = useState<{ path: string; data?: Entries; error?: string } | null>(null);
  const [shown, setShown] = useState(STEP);
  const [account, start, from, to] = ["account", "start", "from", "to"].map((name) => asked.get(name) ?? "");
  const path =
    account && isDay(start) && isDay(to)
      ? `/api/reports/entries?${new URLSearchParams({ account, start, end: to })}`
      : null;

  useEffect(() => {
    if (!path) return;
    let alive = true;
    void call<Entries>(path).then((res) => {
      if (alive) setFound({ path, data: res.data, error: res.error });
    });
    return () => {
      alive = false;
    };
  }, [path]);

  const { data, error } = path && found?.path === path ? found : {};
  const all = data?.months.reduce((n, m) => n + m.rows.length, 0) ?? 0;
  // Two months side by side were an amount each; a longer period was one, so say it.
  const compared = start !== from && isDay(from);
  const total = data && data.months.length > 1 && !compared ? data.months.reduce((s, m) => s + m.total, 0) : null;
  // How many entries came before each month, so that what is drawn stops at ``shown``.
  const months = data?.months.map((m, i) => ({
    ...m,
    rows: m.rows.slice(0, Math.max(0, shown - data.months.slice(0, i).reduce((n, x) => n + x.rows.length, 0))),
  }));

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Back href={`/reports/profit_and_loss${path ? `?from=${from}&to=${to}` : ""}`} label="Profit & Loss" />
      <Title>{data ? accountName(data.account) : "Entries"}</Title>
      {path && (
        <p className="px-1 -mt-3 text-[15px] text-[#9CAAA4]">
          {compared
            ? `${monthName(start.slice(0, 7))} and ${monthName(from.slice(0, 7))}`
            : `${fullDay(start)} to ${fullDay(to)}`}
          {data?.without_gst && ". GST is not included."}
        </p>
      )}
      <Problem>{path ? error : "Select an amount in Profit & Loss."}</Problem>
      {path && !data && !error && <Loading />}
      {data && !all && <Empty title="No entries for these dates">Select other dates.</Empty>}
      {total !== null && (
        <dl className="ng-hero p-5">
          <Sum strong label="Total" value={rs(total)} />
        </dl>
      )}
      {months?.map(
        (m) =>
          m.rows.length > 0 && (
            <section key={m.month} className="flex flex-col gap-3">
              <h2 className="px-1 pt-2 flex justify-between gap-3 text-[17px] font-medium text-[#E6EDEA]">
                {monthName(m.month)} <span className="ng-fig">{rs(m.total)}</span>
              </h2>
              <List>
                {m.rows.map((r, i) => (
                  <ListRow
                    key={i}
                    href={r.href ?? undefined}
                    title={r.who || entryName(r.type)}
                    sub={[r.who && entryName(r.type), r.number].filter(Boolean).join(" ")}
                    right={rs(r.amount)}
                    under={shortDay(r.date)}
                  />
                ))}
              </List>
            </section>
          )
      )}
      <More shown={shown} all={all} onMore={() => setShown(shown + STEP)} />
    </div>
  );
}

export default function EntriesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <EntriesBehind />
    </Suspense>
  );
}
