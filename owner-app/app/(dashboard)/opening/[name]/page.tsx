"use client";

// An amount a customer owed before the business used the app.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import PaymentList from "@/app/components/PaymentList";
import ReasonSheet from "@/app/components/ReasonSheet";
import { Back, Loading, Problem } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, day, rs } from "@/lib/orders";
import type { OpeningBalance } from "@/lib/parties";
import { useRole } from "@/lib/role";

export default function OpeningPage() {
  const name = decodeId(useParams<{ name: string }>().name);
  const [data, setData] = useState<OpeningBalance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const { owner, sells } = useRole();

  const load = useCallback(async () => {
    const res = await call<OpeningBalance>(`/api/parties/opening?name=${encodeURIComponent(name)}`);
    if (res.data) setData(res.data);
    else setError(res.error);
  }, [name]);
  useEffect(() => {
    window.scrollTo(0, 0);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const keep = useCallback(() => setCancelling(false), []);

  if (error) return <Problem>{error}</Problem>;
  if (!data) return <Loading />;
  const customer = `/customers/${encodeURIComponent(data.customer)}`;
  const paid = data.payments.some((p) => !p.reversed);

  return (
    <div className="flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <Back href={customer} label={data.customer_name} />
      <div>
        <h1 className="text-2xl font-medium leading-tight text-[#E6EDEA]">Opening balance</h1>
        <p className="text-[15px] text-[#9CAAA4] mt-1">
          {[data.number && `Invoice ${data.number}`, day(data.date)].filter(Boolean).join(" · ")}
        </p>
      </div>
      <section className="ng-hero p-5 grid grid-cols-2 gap-4">
        <div>
          <div className="text-sm text-[#9CAAA4]">Amount</div>
          <div className="ng-fig text-[28px] leading-tight text-[#E6EDEA]">{rs(data.total)}</div>
        </div>
        <div>
          <div className="text-sm text-[#9CAAA4]">{data.cancelled ? "Status" : data.balance > 0 ? "Balance due" : "Paid"}</div>
          {data.cancelled ? (
            <div className="text-[24px] font-medium leading-[35px] text-[#FCA5A5]">Cancelled</div>
          ) : (
            <div className={`ng-fig text-[28px] leading-tight ${data.balance > 0 ? "text-[#FBBF24]" : "text-[#34D399]"}`}>
              {rs(data.balance > 0 ? data.balance : data.total)}
            </div>
          )}
        </div>
      </section>
      {data.cancel_reason && <p className="px-1 text-[15px] text-[#C9D5CF] break-words">Reason: {data.cancel_reason}</p>}
      <PaymentList title="Payments received" payments={data.payments} tone="text-[#34D399]" canReverse={owner} onReversed={() => void load()} />
      {!data.cancelled && (
        <div className="flex flex-wrap gap-3">
          {sells && data.balance > 0 && (
            <Link href={customer} className="ng-btn ng-btn-secondary">
              Go to customer to receive payment
            </Link>
          )}
          {owner && !paid && (
            <button type="button" className="ng-btn ng-btn-secondary" onClick={() => setCancelling(true)}>
              Cancel opening balance
            </button>
          )}
        </div>
      )}
      {cancelling && (
        <ReasonSheet
          title="Cancel opening balance"
          note={`${rs(data.total)} will no longer be due from ${data.customer_name}.`}
          action="Cancel opening balance"
          placeholder="e.g. Wrong amount entered"
          path="/api/parties/opening-cancel"
          body={{ name: data.name }}
          onClose={keep}
          onDone={() => {
            setCancelling(false);
            void load();
          }}
        />
      )}
    </div>
  );
}
