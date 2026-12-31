"use client";

// One estimate: what was offered, the page to send, and turning it into a sale.

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import BillPaper from "@/app/components/BillPaper";
import Sheet from "@/app/components/Sheet";
import { Back, BottomBar, FullScreen, Loading, Mark, Problem, Sum } from "@/app/components/kit";
import type { Estimate } from "@/lib/estimates";
import { decodeId } from "@/lib/frappe";
import { call, day, discountLabel, photoUrl, rs, units } from "@/lib/orders";
import { usePdf } from "@/lib/pdf";
import { useRole } from "@/lib/role";

export default function EstimatePage() {
  const id = decodeId(useParams<{ id: string }>().id);
  const router = useRouter();
  const { sells } = useRole();
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState<"more" | "paper" | "convert" | null>(null);
  const [busy, setBusy] = useState(false);
  const paper = useRef<HTMLIFrameElement>(null);
  const about = `?name=${encodeURIComponent(id)}`;
  const pdf = usePdf(`/api/estimates/pdf${about}`, estimate?.number ?? null, "estimate");

  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);
  useEffect(() => {
    let alive = true;
    void call<Estimate>(`/api/estimates/one?name=${encodeURIComponent(id)}`).then((res) => {
      if (!alive) return;
      if (res.data) setEstimate(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, [id]);
  const close = useCallback(() => setOpen(null), []);

  if (error) return <Problem>{error}</Problem>;
  if (!estimate) return <Loading />;

  const became = estimate.converted_to;
  const isOpen = estimate.status === "Open";
  const edits = sells && estimate.status !== "Converted";
  const edit = `/estimates/${encodeURIComponent(id)}/edit`;

  async function shut() {
    setBusy(true);
    setProblem(null);
    const res = await call<Estimate>("/api/estimates/close", { estimate: id });
    setBusy(false);
    setOpen(null);
    if (res.data) setEstimate(res.data);
    else setProblem(res.error);
  }

  const row = "px-5 min-h-[56px] text-left text-base text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.04]";
  return (
    <div className="flex flex-col gap-5 max-w-6xl mx-auto w-full">
      <Back href="/estimates" label="Estimates" />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-medium leading-tight text-[#E6EDEA]">{estimate.customer_name}</h1>
          <p className="text-[15px] text-[#9CAAA4] mt-1">
            {[estimate.number, day(estimate.date), estimate.revision > 0 && `Revision ${estimate.revision}`].filter(Boolean).join(" · ")}
          </p>
          {became && (
            <p className="text-[15px] mt-1">
              <Link href={`/bills/${encodeURIComponent(became.name)}`} className="text-[#6EE7B7] underline underline-offset-4">
                Converted to {became.bill_no ? `invoice ${became.bill_no}` : `order ${became.name}`}
              </Link>
            </p>
          )}
        </div>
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
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] items-start">
        <div className="flex flex-col gap-5 min-w-0">
          <section className="ng-hero p-5 grid grid-cols-2 gap-4">
            <div>
              <div className="text-sm text-[#9CAAA4]">Total</div>
              <div className="ng-fig text-[28px] leading-tight text-[#E6EDEA]">{rs(estimate.total)}</div>
            </div>
            <div>
              <div className="text-sm text-[#9CAAA4]">Status</div>
              <div
                className={`text-[24px] font-medium leading-[35px] ${
                  estimate.expired ? "text-[#FCA5A5]" : isOpen ? "text-[#FBBF24]" : became ? "text-[#34D399]" : "text-[#C9D5CF]"
                }`}
              >
                {estimate.expired ? "Expired" : estimate.status}
              </div>
              {estimate.valid_until && !became && <div className="text-sm text-[#9CAAA4]">Valid until {day(estimate.valid_until)}</div>}
            </div>
          </section>

          <section className="ng-card p-4 flex flex-col gap-3.5" aria-label="Items">
            {estimate.items.map((i) => (
              <div key={`${i.goods_item}-${i.rate}`} className="flex gap-3">
                <Mark name={i.goods_item} size={48} photo={photoUrl(i.goods_item, i.photo)} />
                <span className="min-w-0 flex-1">
                  <span className="block text-base text-[#E6EDEA] leading-snug">{i.goods_item}</span>
                  <span className="block ng-fig text-sm text-[#9CAAA4]">
                    {units(i.qty, i.unit)} × {rs(i.rate)}
                  </span>
                </span>
                <span className="ng-fig text-base text-[#E6EDEA] shrink-0">{rs(i.amount)}</span>
              </div>
            ))}
            <dl className="flex flex-col gap-2 border-t border-[#29352F] pt-3.5">
              {estimate.discount > 0 && (
                <Sum label={discountLabel(estimate.discount, estimate.items.reduce((s, i) => s + i.amount, 0))} value={rs(-estimate.discount)} />
              )}
              <Sum label="GST" value={rs(estimate.gst)} />
              <Sum label="Total" value={rs(estimate.total)} strong />
            </dl>
          </section>

          <div className={`grid gap-3 ${edits ? "grid-cols-2 lg:grid-cols-1" : "lg:hidden"}`}>
            <button type="button" className="ng-btn ng-btn-secondary lg:!hidden" onClick={() => setOpen("paper")}>
              View estimate
            </button>
            {edits && (
              <Link href={edit} className="ng-btn ng-btn-secondary">
                Edit estimate
              </Link>
            )}
          </div>
          <Problem>{problem ?? pdf.problem}</Problem>

          <BottomBar>
            <button
              type="button"
              disabled={pdf.waiting}
              onClick={pdf.send}
              className={`ng-btn !min-h-[52px] !text-base ${isOpen && sells ? "ng-btn-secondary" : "ng-btn-primary"}`}
            >
              {pdf.label}
            </button>
            {isOpen && sells && (
              <button type="button" className="ng-btn ng-btn-primary !min-h-[52px] !text-base" onClick={() => setOpen("convert")}>
                Convert
              </button>
            )}
          </BottomBar>
        </div>

        {open !== "paper" && (
          <div className="hidden lg:block min-w-0">
            <BillPaper src={`/api/estimates/html${about}`} stamp={pdf.stamp} />
          </div>
        )}
      </div>

      {open === "convert" && (
        <Sheet open title={`Convert ${estimate.number}`} subtitle="You can revise the items and prices before saving." onClose={close}>
          <div className="flex flex-col gap-3">
            {(
              [
                ["/bills/new", "Create invoice", "The customer takes the items now."],
                ["/orders/new", "Create order", "Items are reserved and delivered later."],
              ] as const
            ).map(([to, label, what]) => (
              <Link key={to} href={`${to}?from=${encodeURIComponent(id)}`} className="ng-card px-4 py-3.5 hover:bg-[#E6EDEA]/[0.03]">
                <span className="block text-base text-[#E6EDEA]">{label}</span>
                <span className="block text-sm text-[#9CAAA4]">{what}</span>
              </Link>
            ))}
          </div>
        </Sheet>
      )}
      {open === "more" && (
        <Sheet open title={`Estimate ${estimate.number}`} onClose={close}>
          <div className="flex flex-col divide-y divide-[#29352F] -mx-5">
            <button type="button" onClick={() => setOpen("paper")} className={row}>
              View or print estimate
            </button>
            {pdf.file && (
              <button type="button" onClick={() => (pdf.download(), close())} className={row}>
                Download PDF
              </button>
            )}
            {edits && (
              <button type="button" onClick={() => router.push(edit)} className={row}>
                {isOpen ? "Edit estimate" : "Edit and reopen"}
              </button>
            )}
            {isOpen && sells && (
              <button type="button" disabled={busy} onClick={shut} className={row}>
                {busy ? "Saving…" : "Close estimate (customer declined)"}
              </button>
            )}
          </div>
        </Sheet>
      )}
      {open === "paper" && (
        <FullScreen
          title={`Estimate ${estimate.number}`}
          back="Close"
          onBack={close}
          right={
            <button type="button" className="ng-btn ng-btn-secondary mr-2" onClick={() => paper.current?.contentWindow?.print()}>
              Print
            </button>
          }
        >
          <div className="mx-auto max-w-[794px]">
            <BillPaper src={`/api/estimates/html${about}`} stamp={pdf.stamp} frame={paper} />
          </div>
        </FullScreen>
      )}
    </div>
  );
}
