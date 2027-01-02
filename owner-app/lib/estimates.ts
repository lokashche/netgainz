// Shared by the Estimates screens, and by every form that keeps a draft.

import { call } from "./orders";
import type { Place } from "./parties";

export type SaleKind = "Invoice" | "Order" | "Estimate";

type Head = {
  name: string;
  /** A draft has none. */
  number: string | null;
  status: "Draft" | "Open" | "Converted" | "Closed";
  /** Open, and past its valid until date. */
  expired: boolean;
  kind: SaleKind;
  customer_name: string;
  date: string;
  valid_until: string | null;
  total: number;
};

export type EstimateRow = Head & { converted_to: string | null; items_text: string };

export type Estimate = Head & {
  source_estimate: string | null;
  customer: string | null;
  phone: string | null;
  promised_on: string | null;
  /** Kept with a draft only. */
  delivery: Place | null;
  revision: number;
  revised_on: string | null;
  items: { goods_item: string; qty: number; rate: number; amount: number; unit: string; photo: string | null; gst: number }[];
  discount: number;
  /** How the discount was chosen on the form, kept with a draft. */
  discount_by: string | null;
  gst: number;
  /** The order behind it; ``bill_no`` once that is invoiced. */
  converted_to: { name: string; bill_no: string | null } | null;
};

export type DraftBody = {
  draft: string;
  kind: SaleKind;
  items: { goods_item: string; qty: number; rate: number }[];
  customer_name: string;
  discount: number;
  discount_by: string | null;
  promised_on: string | null;
  valid_until: string | null;
  delivery: Place | null;
  /** The estimate the sale was started from. */
  estimate: string | null;
};

let saving: Promise<unknown> = Promise.resolve();

/** Save an unfinished sale. It is sent even if the page is closing. */
export function keepDraft(body: DraftBody) {
  const sent = call<{ name: string }>("/api/estimates/draft", body, true);
  saving = sent;
  return sent;
}

/** Once a draft on its way to the server has arrived. */
export const draftSettled = () => saving;

export async function loadDrafts(kind: SaleKind) {
  await saving;
  return call<EstimateRow[]>(`/api/estimates/drafts?kind=${kind}`);
}
