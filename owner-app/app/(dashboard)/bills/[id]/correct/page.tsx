"use client";

// An invoice with a mistake on it: the same form, already filled in.

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import SaleForm from "@/app/components/SaleForm";
import { Loading, Problem } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, type Order } from "@/lib/orders";

export default function CorrectBillPage() {
  const id = decodeId(useParams<{ id: string }>().id);
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Order>(`/api/orders/one?name=${encodeURIComponent(id)}`).then((res) => {
      if (!alive) return;
      if (!res.data) setError(res.error);
      else if (!res.data.is_owner) setError("Only the owner can correct an invoice.");
      else if (!res.data.bill_no || res.data.notes.length) setError("This invoice cannot be corrected.");
      else setOrder(res.data);
    });
    return () => {
      alive = false;
    };
  }, [id]);

  if (error) return <Problem>{error}</Problem>;
  if (!order) return <Loading />;
  return <SaleForm correct={order} />;
}
