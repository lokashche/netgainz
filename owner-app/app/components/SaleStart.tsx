"use client";

import { useEffect, useState } from "react";
import SaleForm from "@/app/components/SaleForm";
import { Back, Loading, Problem } from "@/app/components/kit";
import { type Estimate, type SaleKind } from "@/lib/estimates";
import { call } from "@/lib/orders";

/** A new sale: empty, or filled in from the draft or estimate it is made ``from``. */
export default function SaleStart({ kind, from }: { kind: SaleKind; from?: string }) {
  const [start, setStart] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!from) return;
    let alive = true;
    void call<Estimate>(`/api/estimates/one?name=${encodeURIComponent(from)}`).then((res) => {
      if (!alive) return;
      if (!res.data) setError(res.error);
      else if (res.data.status === "Converted") setError("This estimate has already been converted.");
      else setStart(res.data);
    });
    return () => {
      alive = false;
    };
  }, [from]);

  if (!from) return <SaleForm key={kind} kind={kind} />;
  if (error)
    return (
      <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
        <Back href={kind === "Invoice" ? "/bills" : kind === "Order" ? "/orders" : "/estimates"} label={`${kind}s`} />
        <Problem>{error}</Problem>
      </div>
    );
  if (!start) return <Loading />;
  return <SaleForm key={start.name} kind={kind} from={start} />;
}
