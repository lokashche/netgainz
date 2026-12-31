"use client";

// One supplier: what is owed to them and every bill they sent.

import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import OpeningSheet from "@/app/components/OpeningSheet";
import MoneySheet from "@/app/components/MoneySheet";
import PartySheet from "@/app/components/PartySheet";
import { Back, BottomBar, List, ListRow, Loading, Mark, Problem } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, day, rs } from "@/lib/orders";
import { billTitle, dueText, type Supplier } from "@/lib/parties";
import { useRole } from "@/lib/role";

export default function SupplierPage() {
  const name = decodeId(useParams<{ name: string }>().name);
  const [data, setData] = useState<Supplier | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const [editing, setEditing] = useState(false);
  const [opening, setOpening] = useState(false);
  const { owner, buys } = useRole();

  const load = useCallback(async () => {
    const res = await call<Supplier>(`/api/parties/supplier?name=${encodeURIComponent(name)}`);
    if (res.data) setData(res.data);
    else setError(res.error);
  }, [name]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const close = useCallback(() => setPaying(false), []);
  const closeOpening = useCallback(() => setOpening(false), []);
  const closeEdit = useCallback(() => setEditing(false), []);

  if (error) return <Problem>{error}</Problem>;
  if (!data) return <Loading />;

  return (
    <div className="flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <Back href="/suppliers" label="Suppliers" />
      <div className="flex items-center gap-4">
        <Mark name={data.supplier_name} size={56} />
        <div className="min-w-0">
          <h1 className="text-2xl font-medium text-[#E6EDEA] leading-tight">{data.supplier_name}</h1>
          {data.gstin && <p className="text-sm text-[#9CAAA4] ng-fig">GSTIN {data.gstin}</p>}
          {data.address.line && (
            <p className="text-sm text-[#9CAAA4]">
              {data.address.line}, {data.address.city} {data.address.pincode}
            </p>
          )}
        </div>
      </div>
      <div className="flex gap-3 [&>*]:flex-1">
        {data.mobile_no && (
          <a href={`tel:${data.mobile_no}`} className="ng-btn ng-btn-secondary">
            Call {data.mobile_no}
          </a>
        )}
        {buys && (
          <button type="button" className="ng-btn ng-btn-secondary" onClick={() => setEditing(true)}>
            Edit details
          </button>
        )}
      </div>
      {(data.bills.length > 0 || !data.expenses.length) && (
        <section className="ng-hero p-5">
          <div className="text-sm text-[#9CAAA4]">Balance due</div>
          <div className={`ng-fig text-[30px] leading-tight ${data.owed > 0 ? "text-[#FBBF24]" : "text-[#34D399]"}`}>{rs(data.owed)}</div>
        </section>
      )}
      {data.adds_opening && (
        <div className="flex items-center justify-between gap-3 px-1">
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">Bills</h2>
          <button type="button" className="min-h-[44px] text-[15px] text-[#34D399]" onClick={() => setOpening(true)}>
            + Opening balance
          </button>
        </div>
      )}
      {!data.bills.length && !data.expenses.length && <p className="px-1 text-[15px] text-[#9CAAA4]">No purchases yet.</p>}
      {data.bills.length > 0 && <List>
        {data.bills.map((b) => (
          <ListRow
            key={b.name}
            href={`/purchases/${encodeURIComponent(b.name)}`}
            title={billTitle(b)}
            sub={day(b.date)}
            right={rs(b.total)}
            under={b.cancelled ? "Cancelled" : b.balance <= 0 ? "Paid" : dueText(b.days_left)}
            tone={b.cancelled ? "muted" : b.balance <= 0 ? "good" : b.days_left < 0 ? "late" : "due"}
          />
        ))}
      </List>}
      {data.expenses.length > 0 && (
        <section className="flex flex-col gap-2.5">
          <div className="flex items-baseline justify-between gap-3 px-1">
            <h2 className="text-[17px] font-medium text-[#E6EDEA]">Expenses</h2>
            <span className="ng-fig text-[17px] text-[#E6EDEA]">{rs(data.expenses.reduce((n, e) => n + e.amount, 0))}</span>
          </div>
          <List>
            {data.expenses.map((e) => (
              <ListRow
                key={e.name}
                href={owner ? `/expenses/${encodeURIComponent(e.name)}` : undefined}
                title={e.category}
                sub={day(e.date)}
                right={rs(e.amount)}
              />
            ))}
          </List>
        </section>
      )}
      {owner && data.owed > 0 && (
        <BottomBar>
          <button type="button" className="ng-btn ng-btn-primary !min-h-[52px] !text-base" onClick={() => setPaying(true)}>
            Record payment
          </button>
        </BottomBar>
      )}
      {opening && (
        <OpeningSheet
          kind="supplier"
          party={data.name}
          partyName={data.supplier_name}
          onClose={closeOpening}
          onDone={() => {
            setOpening(false);
            void load();
          }}
        />
      )}
      {editing && (
        <PartySheet
          kind="supplier"
          name={data.name}
          onClose={closeEdit}
          onDone={() => {
            setEditing(false);
            void load();
          }}
        />
      )}
      {paying && (
        <MoneySheet
          title={`Payment to ${data.supplier_name}`}
          note="The payment is applied to the earliest due bill first. This only records the payment. No money is transferred."
          owed={data.owed}
          verb="Record payment"
          path="/api/parties/pay"
          body={{ supplier: data.name }}
          onClose={close}
          onDone={() => {
            setPaying(false);
            void load();
          }}
        />
      )}
    </div>
  );
}
