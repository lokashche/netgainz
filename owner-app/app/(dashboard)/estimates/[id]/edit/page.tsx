"use client";

// An estimate the customer wants changed: the same form, already filled in.

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import SaleForm from "@/app/components/SaleForm";
import { Loading, Problem } from "@/app/components/kit";
import type { Estimate } from "@/lib/estimates";
import { decodeId } from "@/lib/frappe";
import { call } from "@/lib/orders";

export default function EditEstimatePage() {
  const id = decodeId(useParams<{ id: string }>().id);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Estimate>(`/api/estimates/one?name=${encodeURIComponent(id)}`).then((res) => {
      if (!alive) return;
      if (!res.data) setError(res.error);
      else if (res.data.status === "Converted") setError("This estimate has already been converted, so it cannot be edited.");
      else setEstimate(res.data);
    });
    return () => {
      alive = false;
    };
  }, [id]);

  if (error) return <Problem>{error}</Problem>;
  if (!estimate) return <Loading />;
  return <SaleForm kind="Estimate" revise={estimate} />;
}
