"use client";

// Suppliers of a gym or a turf: who they are, and what was spent with each.

import { useCallback, useEffect, useState } from "react";
import PartySheet from "@/app/components/PartySheet";
import { Empty, List, ListRow, Loading, Problem, SearchBox, Title } from "@/app/components/kit";
import { call, matches, rs } from "@/lib/orders";
import type { Purchases } from "@/lib/parties";

export default function SuppliersView() {
  const [data, setData] = useState<Purchases | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const [adding, setAdding] = useState(false);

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
  const add = (
    <button type="button" className="ng-btn ng-btn-primary shrink-0" onClick={() => setAdding(true)}>
      + Add supplier
    </button>
  );
  const all = data?.suppliers ?? [];
  const shown = all.filter((s) => !find.trim() || matches(`${s.supplier_name} ${s.phone ?? ""}`, find.trim()));

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={all.length > 0 && add}>Suppliers</Title>
      <Problem>{error}</Problem>
      {!data && !error && <Loading />}
      {data && !all.length && (
        <Empty title="No suppliers yet" action={add}>
          Save a supplier once, then pick the name when you add stock, equipment or an expense.
        </Empty>
      )}
      {all.length > 0 && (
        <>
          <SearchBox value={find} onChange={setFind} label="Name or phone" />
          <List>
            {shown.map((s) => (
              <ListRow
                key={s.name}
                href={`/suppliers/${encodeURIComponent(s.name)}`}
                mark={s.supplier_name}
                title={s.supplier_name}
                sub={s.phone ?? (s.owed > 0 || s.spent ? undefined : "Nothing bought yet")}
                right={s.owed > 0 ? rs(s.owed) : s.spent ? rs(s.spent) : undefined}
                under={s.owed > 0 ? "to pay" : s.spent ? "spent" : undefined}
                tone={s.owed > 0 ? "due" : "muted"}
              />
            ))}
          </List>
          {!shown.length && <p className="px-1 text-[15px] text-[#9CAAA4]">No supplier matches.</p>}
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
