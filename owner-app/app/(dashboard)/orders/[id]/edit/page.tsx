"use client";

// An order the customer has changed before delivery: the same form, already filled in.

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import SaleForm from "@/app/components/SaleForm";
import { Loading, Problem } from "@/app/components/kit";
import { decodeId } from "@/lib/frappe";
import { call, type Order } from "@/lib/orders";

export default function EditOrderPage() {
  const id = decodeId(useParams<{ id: string }>().id);
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Order>(`/api/orders/one?name=${encodeURIComponent(id)}`).then((res) => {
      if (!alive) return;
      if (!res.data) setError(res.error);
      else if (res.data.status !== "Confirmed") setError("Only an order that is not delivered yet can be edited.");
      else setOrder(res.data);
    });
    return () => {
      alive = false;
    };
  }, [id]);

  if (error) return <Problem>{error}</Problem>;
  if (!order) return <Loading />;
  return <SaleForm kind="Order" revise={order} />;
}
