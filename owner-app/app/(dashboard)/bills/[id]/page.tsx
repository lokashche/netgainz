"use client";

// One sale: what was sold, what is paid and owed, and the invoice to send.

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import BillPaper from "@/app/components/BillPaper";
import CancelOrderSheet from "@/app/components/CancelOrderSheet";
import MoneySheet from "@/app/components/MoneySheet";
import PayModes from "@/app/components/PayModes";
import PaymentList from "@/app/components/PaymentList";
import PayReference from "@/app/components/PayReference";
import Sheet from "@/app/components/Sheet";
import TakeBackSheet from "@/app/components/TakeBackSheet";
import { Back, BottomBar, FullScreen, Loading, Mark, NumInput, Problem, Sum } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { useRole } from "@/lib/role";
import { call, day, discountLabel, newTap, photoUrl, rs, units, type Order } from "@/lib/orders";

type SheetProps = { order: Order; onClose: () => void; onDone: (order: Order) => void };
const BIG = "ng-btn ng-btn-primary w-full !min-h-[52px] !text-base";

function DeliverSheet({ order, onClose, onDone }: SheetProps) {
  const [collect, setCollect] = useState(order.balance > 0 ? String(order.balance) : "");
  const [mode, setMode] = useState<string | null>(null);
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const value = Number(collect) || 0;

  async function save() {
    if (value > 0 && !mode) return setError("Select a payment mode.");
    setBusy(true);
    setError(null);
    const res = await call<Order>("/api/orders/deliver", {
      order: order.name,
      collect: value,
      payment_mode: mode ?? "Cash",
      reference: value > 0 && mode !== "Cash" ? reference : "",
    });
    setBusy(false);
    if (res.data) onDone(res.data);
    else setError(res.error);
  }

  return (
    <Sheet
      open
      title="Deliver order"
      subtitle="Stock is reduced and the invoice is created."
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className={BIG}>
          {busy ? "Saving…" : value > 0 ? `Create invoice, receive ${rs(value)}` : "Create invoice without payment"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <ul className="text-[15px] text-[#E6EDEA] flex flex-col gap-1">
          {order.items.map((i) => (
            <li key={`${i.goods_item}-${i.rate}`}>
              {units(i.qty, i.unit)} × {i.goods_item}
            </li>
          ))}
        </ul>
        {order.balance > 0 && (
          <>
            <label>
              <span className="ng-label">Amount received now (balance due {rs(order.balance)})</span>
              <NumInput
                value={collect}
                onChange={(v) => {
                  setCollect(v);
                  setError(null);
                }}
              />
            </label>
            {value > 0 && (
              <PayModes
                mode={mode}
                onChange={(m) => {
                  setMode(m);
                  setError(null);
                }}
              />
            )}
            {value > 0 && <PayReference mode={mode} value={reference} onChange={setReference} />}
          </>
        )}
      </div>
    </Sheet>
  );
}

function CostSheet({ order, onClose, onDone }: SheetProps) {
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [mode, setMode] = useState<string | null>(null);
  const [tap] = useState(newTap);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!(Number(amount) > 0)) return setError("Enter an amount.");
    if (!mode) return setError("Select a payment mode.");
    setBusy(true);
    setError(null);
    const res = await call<Order>("/api/orders/cost", {
      order: order.name,
      amount: Number(amount),
      note,
      payment_mode: mode,
      request_id: tap,
    });
    setBusy(false);
    if (res.data) onDone(res.data);
    else setError(res.error);
  }

  return (
    <Sheet
      open
      title="Add expense"
      subtitle="Transport, labour or other expense for this sale."
      onClose={onClose}
      error={error}
      footer={
        <button type="button" disabled={busy} onClick={save} className={BIG}>
          {busy ? "Saving…" : "Save expense"}
        </button>
      }
    >
      <div className="flex flex-col gap-4" onChange={() => setError(null)}>
        <label>
          <span className="ng-label">Amount</span>
          <NumInput value={amount} onChange={setAmount} />
        </label>
        <label>
          <span className="ng-label">Description (optional)</span>
          <input className="ng-input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Transport to venue" />
        </label>
        <PayModes
          mode={mode}
          onChange={(m) => {
            setMode(m);
            setError(null);
          }}
        />
      </div>
    </Sheet>
  );
}

function EarnedSheet({ earned, onClose, onCost }: { earned: NonNullable<Order["earned"]>; onClose: () => void; onCost?: () => void }) {
  return (
    <Sheet
      open
      title="Gross profit"
      subtitle="Visible to the owner and the accountant only. Not shown on the invoice."
      onClose={onClose}
      footer={
        onCost && (
          <button type="button" className="ng-btn ng-btn-secondary w-full" onClick={onCost}>
            Add expense
          </button>
        )
      }
    >
      <div className="flex flex-col gap-4">
        <div>
          <div className={`ng-fig text-4xl ${earned.left < 0 ? "text-[#FCA5A5]" : "text-[#34D399]"}`}>{rs(earned.left)}</div>
          <div className="text-sm text-[#9CAAA4] mt-1">{earned.left_pct}% margin, before rent and salaries</div>
        </div>
        <dl className="flex flex-col gap-2.5 border-t border-[#29352F] pt-4">
          <Sum label="Sales, before GST" value={rs(earned.revenue)} />
          <Sum label="Cost of items sold" value={rs(-earned.goods_cost)} />
          {earned.expenses.map((e) => (
            <Sum key={e.name} label={e.notes || "Delivery"} value={rs(-e.amount)} />
          ))}
        </dl>
        {earned.cost_unknown.length > 0 && (
          <p className="text-sm text-[#9CAAA4]">
            {`No cost price is recorded for ${earned.cost_unknown.join(", ")}. This cost is not deducted.`}
          </p>
        )}
      </div>
    </Sheet>
  );
}

export default function BillPage() {
  const id = decodeId(useParams<{ id: string }>().id);
  const router = useRouter();
  const { sells } = useRole();
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState<"deliver" | "collect" | "cost" | "earned" | "more" | "paper" | "back" | "cancel" | "cancel-order" | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [crediting, setCrediting] = useState(false);
  const [stamp, setStamp] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const paper = useRef<HTMLIFrameElement>(null);

  // Arriving from halfway down another screen, start at the top.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  const load = useCallback(async () => {
    const res = await call<Order>(`/api/orders/one?name=${encodeURIComponent(id)}`);
    if (res.data) setOrder(res.data);
    else setError(res.error);
  }, [id]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);

  // The file is fetched ahead of the tap: a phone only opens its share list if
  // nothing slow happens in between.
  const billNo = order?.bill_no ?? null;
  useEffect(() => {
    if (!billNo) return;
    let alive = true;
    void fetch(`/api/bills/pdf?name=${encodeURIComponent(id)}`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error((await res.json().catch(() => null))?.error);
        const blob = await res.blob();
        if (alive) setFile(new File([blob], `${billNo}.pdf`, { type: "application/pdf" }));
      })
      .catch((e: Error) => {
        if (alive) setFileError(e.message || "The invoice PDF could not be created.");
      });
    return () => {
      alive = false;
    };
  }, [billNo, id, stamp]);

  const close = useCallback(() => setOpen(null), []);
  const again = useCallback(() => {
    setFile(null);
    setFileError(null);
    setStamp((n) => n + 1);
  }, []);
  const done = useCallback(
    (next: Order) => {
      setOrder(next);
      setOpen(null);
      again();
    },
    [again]
  );

  if (error) return <Problem>{error}</Problem>;
  if (!order) return <Loading />;

  const billed = !!order.bill_no;
  const pending = order.status === "Confirmed";
  const other = order.corrects ?? order.corrected_by;
  const canShare = !!file && typeof navigator !== "undefined" && !!navigator.canShare?.({ files: [file] });

  function download() {
    if (!file) return;
    const url = URL.createObjectURL(file);
    const a = document.createElement("a");
    a.href = url;
    a.download = file.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
  async function send() {
    setProblem(null);
    if (fileError) return again();
    if (!file || !order) return;
    if (!canShare) return download();
    try {
      await navigator.share({ files: [file], title: `Invoice ${order.bill_no}` });
    } catch (e) {
      // Closing the share list is not a problem worth a message.
      if ((e as Error).name !== "AbortError") setProblem("Sharing is not available. Download the invoice instead.");
    }
  }
  async function applyCredit() {
    if (!order) return;
    setCrediting(true);
    setProblem(null);
    const res = await call<Order>("/api/bills/use-credit", { order: order.name });
    setCrediting(false);
    if (res.data) done(res.data);
    else setProblem(res.error);
  }
  const sendLabel = fileError ? "Retry invoice PDF" : !file ? "Preparing…" : canShare ? "Share invoice" : "Download invoice";
  const collects = sells && billed && order.balance > 0;

  return (
    <div className="flex flex-col gap-5 max-w-6xl mx-auto w-full">
      <Back href={billed ? "/bills" : "/orders"} label={billed ? "Invoices" : "Orders"} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-medium leading-tight">
            <Link href={`/customers/${encodeURIComponent(order.customer)}`} className="text-[#E6EDEA] hover:text-[#6EE7B7]">
              {order.customer_name} <span className="text-[#9CAAA4]" aria-hidden="true">›</span>
            </Link>
          </h1>
          <p className="text-[15px] text-[#9CAAA4] mt-1">
            {billed ? `${order.bill_no} · ${day(order.delivered_on)}` : `Order · Delivery date ${day(order.promised_on)}`}
          </p>
          {other && (
            <p className="text-[15px] mt-1">
              <Link href={`/bills/${encodeURIComponent(other.name)}`} className="text-[#6EE7B7] underline underline-offset-4">
                {order.corrected_by ? "Replaced by" : "Replaces"} {other.bill_no}
              </Link>
            </p>
          )}
        </div>
        {(billed || (pending && order.is_owner)) && (
          <button
            type="button"
            aria-label="More actions"
            onClick={() => setOpen("more")}
            className="grid place-items-center w-12 h-12 -mr-2 shrink-0 text-[#C9D5CF] hover:text-[#E6EDEA]"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <circle cx="5" cy="12" r="2" />
              <circle cx="12" cy="12" r="2" />
              <circle cx="19" cy="12" r="2" />
            </svg>
          </button>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] items-start">
        <div className="flex flex-col gap-5 min-w-0">
          <section className="ng-hero p-5 grid grid-cols-2 gap-4">
            <div>
              <div className="text-sm text-[#9CAAA4]">Total</div>
              <div className="ng-fig text-[28px] leading-tight text-[#E6EDEA]">{rs(order.total)}</div>
            </div>
            <div>
              {order.cancelled ? (
                <>
                  <div className="text-sm text-[#9CAAA4]">Status</div>
                  <div className="text-[24px] font-medium leading-[35px] text-[#FCA5A5]">Cancelled</div>
                </>
              ) : (
                <>
                  <div className="text-sm text-[#9CAAA4]">{order.balance > 0 ? "Balance due" : "Paid"}</div>
                  <div className={`ng-fig text-[28px] leading-tight ${order.balance > 0 ? "text-[#FBBF24]" : "text-[#34D399]"}`}>
                    {rs(order.balance > 0 ? order.balance : order.paid)}
                  </div>
                </>
              )}
            </div>
          </section>

          {order.cancel_reason && (
            <p className="px-1 text-[15px] text-[#C9D5CF] break-words">
              {[
                `Reason: ${order.cancel_reason}`,
                order.advance_refunded > 0 && `Advance of ${rs(order.advance_refunded)} refunded`,
                order.advance_kept > 0 && `Advance of ${rs(order.advance_kept)} kept as credit`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          )}

          {collects && order.credit > 0 && (
            <div className="ng-card p-4 flex items-center justify-between gap-3">
              <span className="text-[15px] text-[#C9D5CF]">
                Credit balance: <span className="ng-fig text-[#E6EDEA]">{rs(order.credit)}</span> from sales returns.
              </span>
              <button type="button" disabled={crediting} onClick={applyCredit} className="ng-btn ng-btn-secondary shrink-0">
                {crediting ? "Saving…" : "Apply credit"}
              </button>
            </div>
          )}

          <section className="ng-card p-4 flex flex-col gap-3.5" aria-label="Items">
            {order.items.map((i) => (
              <div key={`${i.goods_item}-${i.rate}`} className="flex gap-3">
                <Mark name={i.goods_item} size={48} photo={photoUrl(i.goods_item, i.photo)} />
                <span className="min-w-0 flex-1">
                  <span className="block text-base text-[#E6EDEA] leading-snug">{i.goods_item}</span>
                  <span className="block ng-fig text-sm text-[#9CAAA4]">
                    {units(i.qty, i.unit)} × {rs(i.rate)}
                  </span>
                  {i.returned > 0 && <span className="block text-sm text-[#FBBF24]">{units(i.returned, i.unit)} returned</span>}
                </span>
                <span className="ng-fig text-base text-[#E6EDEA] shrink-0">{rs(i.amount)}</span>
              </div>
            ))}
            <dl className="flex flex-col gap-2 border-t border-[#29352F] pt-3.5">
              {order.discount > 0 && <Sum label={discountLabel(order.discount, order.items.reduce((s, i) => s + i.amount, 0))} value={rs(-order.discount)} />}
              <Sum label="GST" value={rs(order.gst)} />
              <Sum label="Total" value={rs(order.total)} strong />
              {order.returned > 0 && <Sum label="Credit notes" value={rs(-order.returned)} />}
              {!billed && order.paid > 0 && <Sum label="Advance received" value={rs(order.paid)} />}
            </dl>
          </section>

          <PaymentList
            title="Payments received"
            payments={order.payments}
            tone="text-[#34D399]"
            canReverse={order.is_owner}
            onReversed={() => {
              again();
              void load();
            }}
          />
          {order.notes.length > 0 && (
            <section className="ng-card overflow-hidden" aria-label="Sales returns">
              <h2 className="text-[15px] font-medium text-[#E6EDEA] px-4 pt-4">Sales returns</h2>
              <div className="divide-y divide-[#29352F]">
                {order.notes.map((n) => (
                  <button
                    key={n.name}
                    type="button"
                    onClick={() => {
                      setNote(n.name);
                      setOpen("paper");
                    }}
                    className="w-full flex items-center justify-between gap-3 px-4 py-3 min-h-[60px] text-left hover:bg-[#E6EDEA]/[0.03]"
                  >
                    <span className="min-w-0">
                      <span className="block text-[15px] text-[#E6EDEA]">Credit note {n.name}</span>
                      <span className="block text-sm text-[#9CAAA4]">
                        {[
                          day(n.date),
                          n.given_back > 0 && `${rs(n.given_back)} refunded`,
                          n.held > 0 && `${rs(n.held)} held as credit`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                    <span className="ng-fig text-[15px] text-[#E6EDEA] shrink-0">
                      {rs(n.amount)} <span className="text-[#9CAAA4]" aria-hidden="true">›</span>
                    </span>
                  </button>
                ))}
              </div>
            </section>
          )}
          {billed && (
            <button type="button" className="ng-btn ng-btn-secondary lg:!hidden" onClick={() => setOpen("paper")}>
              View invoice
            </button>
          )}
          <Problem>{problem ?? fileError}</Problem>

          {(billed || (pending && sells)) && (
            <BottomBar>
              {pending && (
                <button type="button" className={BIG} onClick={() => setOpen("deliver")}>
                  Deliver and create invoice
                </button>
              )}
              {billed && (
                <button
                  type="button"
                  disabled={!file && !fileError}
                  className={`ng-btn !min-h-[52px] !text-base ${collects ? "ng-btn-secondary" : "ng-btn-primary"}`}
                  onClick={send}
                >
                  {sendLabel}
                </button>
              )}
              {collects && (
                <button type="button" className={BIG} onClick={() => setOpen("collect")}>
                  Receive payment
                </button>
              )}
            </BottomBar>
          )}
        </div>

        {billed && open !== "paper" && (
          <div className="hidden lg:block min-w-0">
            <BillPaper order={order.name} stamp={stamp} />
          </div>
        )}
      </div>

      {open === "deliver" && <DeliverSheet order={order} onClose={close} onDone={done} />}
      {open === "cost" && <CostSheet order={order} onClose={close} onDone={done} />}
      {open === "earned" && order.earned && (
        <EarnedSheet earned={order.earned} onClose={close} onCost={order.is_owner ? () => setOpen("cost") : undefined} />
      )}
      {open === "collect" && (
        <MoneySheet
          title="Receive payment"
          note={`Balance due: ${rs(order.balance)}`}
          owed={order.balance}
          verb="Receive payment"
          path="/api/bills/collect"
          body={{ order: order.name }}
          onClose={close}
          onDone={() => {
            setOpen(null);
            again();
            void load();
          }}
        />
      )}
      {open === "more" && (
        <Sheet open title={billed ? `Invoice ${order.bill_no}` : "Order"} onClose={close}>
          <div className="flex flex-col divide-y divide-[#29352F] -mx-5">
            {(
              [
                ["View or print invoice", () => setOpen("paper"), billed],
                ["Download PDF", () => (download(), close()), !!file],
                ["Correct invoice", () => router.push(`/bills/${encodeURIComponent(order.name)}/correct`), billed && order.is_owner && !order.notes.length],
                ["View gross profit", () => setOpen("earned"), !!order.earned],
                ["Add expense", () => setOpen("cost"), order.is_owner && !order.cancelled],
                ["Record sales return", () => setOpen("back"), billed && order.is_owner && !order.cancelled],
                ["Cancel invoice", () => setOpen("cancel"), billed && order.is_owner && !order.cancelled],
                ["Cancel order", () => setOpen("cancel-order"), pending && order.is_owner],
              ] as const
            )
              .filter(([, , show]) => show)
              .map(([label, go]) => (
                <button key={label} type="button" onClick={go} className="px-5 min-h-[56px] text-left text-base text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.04]">
                  {label}
                </button>
              ))}
          </div>
        </Sheet>
      )}
      {open === "cancel-order" && <CancelOrderSheet order={order} onClose={close} onDone={done} />}
      {(open === "back" || open === "cancel") && (
        <TakeBackSheet order={order} whole={open === "cancel"} onClose={close} onDone={done} />
      )}
      {open === "paper" && (
        <FullScreen
          title={note ? "Credit note" : `Invoice ${order.bill_no}`}
          back="Close"
          onBack={() => {
            setNote(null);
            close();
          }}
          right={
            <>
              {note && (
                <a
                  className="ng-btn ng-btn-secondary mr-2"
                  href={`/api/bills/pdf?name=${encodeURIComponent(order.name)}&note=${encodeURIComponent(note)}`}
                  download={`${note}.pdf`}
                >
                  Download
                </a>
              )}
              <button type="button" className="ng-btn ng-btn-secondary mr-2" onClick={() => paper.current?.contentWindow?.print()}>
                Print
              </button>
            </>
          }
        >
          <div className="mx-auto max-w-[794px]">
            <BillPaper order={order.name} note={note ?? undefined} stamp={stamp} frame={paper} />
          </div>
        </FullScreen>
      )}
    </div>
  );
}
