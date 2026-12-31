"use client";

import { useEffect, useState } from "react";
import { List, ListRow } from "@/app/components/kit";
import { loadDrafts, type EstimateRow, type SaleKind } from "@/lib/estimates";
import { rs, shortDay } from "@/lib/orders";
import { useRole } from "@/lib/role";

const NEW: Record<SaleKind, string> = { Invoice: "/bills/new", Order: "/orders/new", Estimate: "/estimates/new" };

/** Forms left before they were saved, above the list they belong to. */
export default function Drafts({ kind }: { kind: SaleKind }) {
  const { sells } = useRole();
  const [drafts, setDrafts] = useState<EstimateRow[]>([]);

  useEffect(() => {
    if (!sells) return;
    let alive = true;
    // The list below says so if the server cannot be reached.
    void loadDrafts(kind).then((res) => alive && res.data && setDrafts(res.data));
    return () => {
      alive = false;
    };
  }, [kind, sells]);

  if (!drafts.length) return null;
  return (
    <section aria-label="Drafts">
      <h2 className="text-sm text-[#9CAAA4] px-1 mb-2">Drafts ({drafts.length})</h2>
      <List>
        {drafts.map((d) => (
          <ListRow
            key={d.name}
            href={`${NEW[kind]}?from=${encodeURIComponent(d.name)}`}
            mark={d.customer_name || "Draft"}
            title={d.customer_name || (kind === "Invoice" ? "Walk-in" : "No customer selected")}
            sub={`${shortDay(d.date)} · ${d.items_text}`}
            right={rs(d.total)}
            under="Before GST"
          />
        ))}
      </List>
    </section>
  );
}
