"use client";

// One supplier bill: what came in, what is still owed on it, and paying it.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import MoneySheet from "@/app/components/MoneySheet";
import PaymentList from "@/app/components/PaymentList";
import ReasonSheet from "@/app/components/ReasonSheet";
import { Back, BottomBar, Loading, Mark, Problem, Sum } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, day, photoUrl, rs, units } from "@/lib/orders";
import { billTitle, dueText, type SupplierBillPage } from "@/lib/parties";
import { useRole } from "@/lib/role";

export default function PurchaseBillPage() {
  const name = decodeId(useParams<{ bill: string }>().bill);
  const [bill, setBill] = useState<SupplierBillPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const { owner } = useRole();

  const load = useCallback(async () => {
    const res = await call<SupplierBillPage>(`/api/parties/purchase?name=${encodeURIComponent(name)}`);
    if (res.data) setBill(res.data);
    else setError(res.error);
  }, [name]);
  useEffect(() => {
    window.scrollTo(0, 0);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);
  const close = useCallback(() => setPaying(false), []);
  const keep = useCallback(() => setCancelling(false), []);

  if (error) return <Problem>{error}</Problem>;
  if (!bill) return <Loading />;

  return (
    <div className="flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <Back href="/purchases" label="Purchases" />
      <div>
        <h1 className="text-2xl font-medium leading-tight">
          <Link href={`/suppliers/${encodeURIComponent(bill.supplier)}`} className="text-[#E6EDEA] hover:text-[#6EE7B7]">
            {bill.supplier_name} <span className="text-[#9CAAA4]" aria-hidden="true">›</span>
          </Link>
        </h1>
        <p className="text-[15px] text-[#9CAAA4] mt-1">
          {billTitle(bill)} · {day(bill.date)}
        </p>
      </div>
      <section className="ng-hero p-5 grid grid-cols-2 gap-4">
        <div>
          <div className="text-sm text-[#9CAAA4]">Total</div>
          <div className="ng-fig text-[28px] leading-tight text-[#E6EDEA]">{rs(bill.total)}</div>
        </div>
        <div>
          <div className="text-sm text-[#9CAAA4]">{bill.cancelled ? "Status" : bill.balance > 0 ? dueText(bill.days_left) : "Paid"}</div>
          {bill.cancelled ? (
            <div className="text-[24px] font-medium leading-[35px] text-[#FCA5A5]">Cancelled</div>
          ) : (
            <div className={`ng-fig text-[28px] leading-tight ${bill.balance > 0 ? "text-[#FBBF24]" : "text-[#34D399]"}`}>
              {rs(bill.balance > 0 ? bill.balance : bill.total)}
            </div>
          )}
        </div>
      </section>
      {bill.cancel_reason && <p className="px-1 text-[15px] text-[#C9D5CF] break-words">Reason: {bill.cancel_reason}</p>}
      <section className="ng-card p-4 flex flex-col gap-3.5" aria-label="Items">
        {bill.items.map((i, n) => (
          <div key={n} className="flex gap-3">
            <Mark name={i.item} size={48} photo={photoUrl(i.goods_item ?? "", i.photo)} />
            <span className="min-w-0 flex-1">
              <span className="block text-base text-[#E6EDEA] leading-snug">{i.item}</span>
              <span className="block ng-fig text-sm text-[#9CAAA4]">
                {units(i.qty, i.unit)} × {rs(i.rate)}
              </span>
            </span>
            <span className="ng-fig text-base text-[#E6EDEA] shrink-0">{rs(i.amount)}</span>
          </div>
        ))}
        <dl className="flex flex-col gap-2 border-t border-[#29352F] pt-3.5">
          <Sum label="Subtotal" value={rs(bill.goods_cost)} />
          {bill.gst > 0 && <Sum label="Input GST" value={rs(bill.gst)} />}
          <Sum label="Total" value={rs(bill.total)} strong />
        </dl>
      </section>
      <PaymentList title="Payments made" payments={bill.payments} canReverse={owner} onReversed={() => void load()} />
      {owner && bill.balance > 0 && (
        <BottomBar>
          <button type="button" className="ng-btn ng-btn-primary !min-h-[52px] !text-base" onClick={() => setPaying(true)}>
            Record payment
          </button>
        </BottomBar>
      )}
      {owner && !bill.cancelled && (
        <button type="button" className="ng-btn ng-btn-secondary self-start" onClick={() => setCancelling(true)}>
          {bill.opening ? "Cancel opening balance" : "Cancel bill"}
        </button>
      )}
      {cancelling && (
        <ReasonSheet
          title={bill.opening ? "Cancel opening balance" : "Cancel bill"}
          note={bill.opening ? `${rs(bill.total)} will no longer be due to ${bill.supplier_name}.` : "Its items are taken out of stock and nothing is due on it. The bill stays in the list as Cancelled, and its number can be entered again."}
          action={bill.opening ? "Cancel opening balance" : "Cancel bill"}
          placeholder="e.g. Wrong quantity entered"
          path="/api/parties/cancel-bill"
          body={{ bill: bill.name }}
          onClose={keep}
          onDone={() => {
            setCancelling(false);
            void load();
          }}
        />
      )}
      {paying && (
        <MoneySheet
          title={`Payment to ${bill.supplier_name}`}
          note={`${billTitle(bill)}. Balance due: ${rs(bill.balance)}. This only records the payment. No money is transferred.`}
          owed={bill.balance}
          verb="Record payment"
          path="/api/parties/pay"
          body={{ supplier: bill.supplier, bill: bill.name }}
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
