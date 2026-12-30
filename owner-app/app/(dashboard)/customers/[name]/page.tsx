"use client";

// One customer: what they owe, their bills, and what is promised to them.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import MoneySheet from "@/app/components/MoneySheet";
import PayModes from "@/app/components/PayModes";
import Sheet from "@/app/components/Sheet";
import PartySheet from "@/app/components/PartySheet";
import { Back, BottomBar, List, ListRow, Loading, Mark, Problem } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, day, newTap, rs } from "@/lib/orders";
import type { Customer } from "@/lib/parties";

function GiveBackSheet({ data, onClose, onDone }: { data: Customer; onClose: () => void; onDone: () => void }) {
  const [mode, setMode] = useState<string | null>(null);
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!mode) return setError("Giving it back by cash, UPI, card or bank? Pick one.");
    setBusy(true);
    setError(null);
    const res = await call("/api/bills/give-back", { customer: data.name, payment_mode: mode, request_id: tap });
    setBusy(false);
    if (res.error) setError(res.error);
    else onDone();
  }

  return (
    <Sheet
      open
      title={`Give ${rs(data.credit)} back`}
      subtitle="This records what you gave; it does not move money."
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base">
          {busy ? "Saving…" : `Give back ${rs(data.credit)}`}
        </button>
      }
    >
      <PayModes
        mode={mode}
        onChange={(m) => {
          setMode(m);
          setError(null);
        }}
      />
    </Sheet>
  );
}

export default function CustomerPage() {
  const name = decodeId(useParams<{ name: string }>().name);
  const [data, setData] = useState<Customer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [collecting, setCollecting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [giving, setGiving] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await call<Customer>(`/api/parties/customer?name=${encodeURIComponent(name)}`);
    if (res.data) setData(res.data);
    else setError(res.error);
  }, [name]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const close = useCallback(() => setCollecting(false), []);
  const closeEdit = useCallback(() => setEditing(false), []);
  const closeGive = useCallback(() => setGiving(false), []);

  if (error) return <Problem>{error}</Problem>;
  if (!data) return <Loading />;

  return (
    <div className="flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <Back href="/customers" label="Customers" />
      <div className="flex items-center gap-4">
        <Mark name={data.customer_name} size={56} />
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-medium text-[#E6EDEA] leading-tight">{data.customer_name}</h1>
          {data.gstin && <p className="text-sm text-[#9CAAA4] ng-fig">GST {data.gstin}</p>}
          {data.address.line && (
            <p className="text-sm text-[#9CAAA4]">
              {data.address.line}, {data.address.city} {data.address.pincode}
            </p>
          )}
        </div>
      </div>
      {!data.walk_in && (
        <div className="flex gap-3 [&>*]:flex-1">
          {data.mobile_no && (
            <a href={`tel:${data.mobile_no}`} className="ng-btn ng-btn-secondary">
              Call {data.mobile_no}
            </a>
          )}
          {data.member ? (
            <Link href={`/members/${encodeURIComponent(data.member)}`} className="ng-btn ng-btn-secondary">
              Member page
            </Link>
          ) : (
            <button type="button" className="ng-btn ng-btn-secondary" onClick={() => setEditing(true)}>
              Edit details
            </button>
          )}
        </div>
      )}
      {note && (
        <p role="status" className="rounded-lg bg-[#34D399]/[0.1] px-3.5 py-3 text-[15px] text-[#D1FAE5]">
          {note}
        </p>
      )}
      <section className="ng-hero p-5 grid grid-cols-2 gap-4">
        <div>
          <div className="text-sm text-[#9CAAA4]">Owes you</div>
          <div className={`ng-fig text-[28px] leading-tight ${data.owed > 0 ? "text-[#FBBF24]" : "text-[#34D399]"}`}>{rs(data.owed)}</div>
        </div>
        <div>
          <div className="text-sm text-[#9CAAA4]">Bought so far</div>
          <div className="ng-fig text-[28px] leading-tight text-[#E6EDEA]">{rs(data.billed)}</div>
        </div>
      </section>

      {data.credit > 0 && (
        <div className="ng-card p-4 flex items-center justify-between gap-3">
          <span className="text-[15px] text-[#C9D5CF]">
            You hold <span className="ng-fig text-[#E6EDEA]">{rs(data.credit)}</span> of theirs, for their next bill.
          </span>
          {data.is_owner && (
            <button type="button" className="ng-btn ng-btn-secondary shrink-0" onClick={() => setGiving(true)}>
              Give it back
            </button>
          )}
        </div>
      )}

      {data.orders.length > 0 && (
        <section className="flex flex-col gap-2.5">
          <h2 className="text-[17px] font-medium text-[#E6EDEA] px-1">To deliver</h2>
          <List>
            {data.orders.map((o) => (
              <ListRow
                key={o.name}
                href={`/bills/${encodeURIComponent(o.name)}`}
                title={o.items_text}
                sub={`Needed ${day(o.promised_on)}`}
                right={rs(o.total)}
                under={o.paid > 0 ? `${rs(o.paid)} advance` : undefined}
              />
            ))}
          </List>
        </section>
      )}

      <section className="flex flex-col gap-2.5">
        <h2 className="text-[17px] font-medium text-[#E6EDEA] px-1">Bills</h2>
        {data.bills.length ? (
          <List>
            {data.bills.map((b) => (
              <ListRow
                key={b.bill_no}
                href={b.href ?? undefined}
                title={b.what ?? day(b.date)}
                sub={b.what ? `${day(b.date)} · ${b.bill_no}` : b.bill_no}
                right={rs(b.total)}
                under={b.balance <= 0 ? "Paid" : `${rs(b.balance)} left`}
                tone={b.balance > 0 ? "due" : "good"}
              />
            ))}
          </List>
        ) : (
          <p className="px-1 text-[15px] text-[#9CAAA4]">No bills yet.</p>
        )}
      </section>

      {data.owed > 0 && !data.walk_in && (
        <BottomBar>
          <button type="button" className="ng-btn ng-btn-primary !min-h-[52px] !text-base" onClick={() => setCollecting(true)}>
            Collect payment
          </button>
        </BottomBar>
      )}
      {editing && (
        <PartySheet
          kind="customer"
          name={data.name}
          onClose={closeEdit}
          onDone={() => {
            setEditing(false);
            void load();
          }}
        />
      )}
      {giving && (
        <GiveBackSheet
          data={data}
          onClose={closeGive}
          onDone={() => {
            setGiving(false);
            setNote(`${rs(data.credit)} given back.`);
            void load();
          }}
        />
      )}
      {collecting && (
        <MoneySheet
          title={`From ${data.customer_name}`}
          note={`${rs(data.owed)} is owed. The oldest bill is cleared first.`}
          owed={data.owed}
          verb="Collect"
          path="/api/parties/collect"
          body={{ customer: data.name }}
          onClose={close}
          onDone={(amount) => {
            setCollecting(false);
            setNote(`${rs(amount)} collected.`);
            void load();
          }}
        />
      )}
    </div>
  );
}
