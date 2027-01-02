// Shared by the Stock and Orders screens.

import { extractFrappeError } from "./frappe";
import type { Place } from "./parties";

export type Goods = {
  name: string;
  goods_name: string;
  unit: string;
  sell_price: number;
  gst_rate: number;
  photo: string | null;
  /** 0 for something billed without counting pieces. */
  track_stock: 0 | 1;
  on_hand: number;
  promised: number;
  free: number;
  /** Cost is sent to the owner only. */
  value?: number;
  average_cost?: number;
  gst_hsn_code?: string | null;
};

export type GoodsList = {
  goods: Goods[];
  is_owner: boolean;
  stock_value?: number;
  owed_to_suppliers?: number;
};

export type OrderRow = {
  name: string;
  customer: string;
  customer_name: string;
  promised_on: string | null;
  delivered_on: string | null;
  status: "Confirmed" | "Delivered" | "Cancelled";
  total: number;
  paid: number;
  balance: number;
  items_text: string;
};

export type OrderList = { orders: OrderRow[]; to_deliver: number; to_collect: number };

/** Credit set against a bill has no ``name``: there is no payment to reverse. */
export type Payment = {
  name?: string;
  date: string;
  mode: string | null;
  amount: number;
  reference?: string | null;
  reversed?: boolean;
  reason?: string | null;
};

export type Order = {
  name: string;
  customer: string;
  phone: string | null;
  payments: Payment[];
  customer_name: string;
  order_date: string;
  promised_on: string | null;
  delivered_on: string | null;
  delivery: (Place & { state: string }) | null;
  status: "Confirmed" | "Delivered" | "Cancelled";
  items: {
    goods_item: string;
    photo: string | null;
    qty: number;
    unit: string;
    rate: number;
    amount: number;
    /** Its line on the bill, once there is one. */
    line: string | null;
    returned: number;
    /** What one is worth on the bill: after discount, with GST. */
    each: number;
  }[];
  total: number;
  /** Came back, GST and all. */
  returned: number;
  cancelled: boolean;
  cancel_reason: string | null;
  /** What happened to the advance on an order cancelled before delivery. */
  advance_refunded: number;
  advance_kept: number;
  /** The invoice this one replaced, and the one that replaced it. */
  corrects: { name: string; bill_no: string } | null;
  corrected_by: { name: string; bill_no: string } | null;
  notes: { name: string; date: string; amount: number; given_back: number; held: number }[];
  /** Held for this customer from goods they returned. */
  credit: number;
  /** Taken off before GST. */
  discount: number;
  gst: number;
  bill_no: string | null;
  /** What the invoice was called before the owner renumbered it. */
  earlier_number: string | null;
  paid: number;
  balance: number;
  is_owner: boolean;
  earned: {
    revenue: number;
    goods_cost: number;
    expenses: { name: string; amount: number; notes: string | null }[];
    expenses_total: number;
    left: number;
    left_pct: number;
    /** Sold without a known cost, so "left" is before whatever these cost. */
    cost_unknown: string[];
  } | null;
};

export const WALK_IN = "Walk-in Customer";

/** Where an item's photo is; the address changes when the photo does. */
export const photoUrl = (item: string, photo?: string | null) =>
  photo ? `/api/goods/photo?name=${encodeURIComponent(item)}&v=${encodeURIComponent(photo.split("/").pop() ?? "")}` : undefined;

/** "Set" and "Nos" the way a shop says them. */
export const units = (qty: number, unit: string) =>
  unit === "Set" ? `${qty} ${qty === 1 ? "set" : "sets"}` : `${qty}`;

/** Letters and digits only, so "nk ln04" finds "NK-LN04". */
export const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
export const matches = (name: string, find: string) => {
  const whole = plain(name);
  return find.split(/\s+/).every((word) => whole.includes(plain(word)));
};

/** One per form: sent again after a lost reply, it is not entered twice. */
export const newTap = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;

export const PAYMENT_MODES = ["Cash", "UPI", "Card", "Bank Transfer"];

export function rs(amount: number): string {
  const value = Math.round(amount * 100) / 100;
  const whole = Math.abs(value % 1) < 0.005;
  const digits = whole ? 0 : 2;
  const text = Math.abs(value).toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${value < 0 ? "−" : ""}₹${text}`;
}

/** What a sale comes to: prices are before GST, the discount comes off, then GST is added. */
export function sums(lines: { qty: number; price: number; gst: number }[], discount: number) {
  const items = lines.reduce((s, l) => s + l.qty * l.price, 0);
  const share = items > 0 ? Math.max(0, items - discount) / items : 0;
  const gst = lines.reduce((s, l) => s + (l.qty * l.price * share * l.gst) / 100, 0);
  return { items, taxable: items * share, gst, total: items * share + gst };
}

/** "Discount 10%" when it is a whole percent of the items, otherwise "Discount". */
export function discountLabel(discount: number, items: number): string {
  const pct = items > 0 ? Math.round((100 * discount) / items) : 0;
  return pct > 0 && Math.abs((items * pct) / 100 - discount) < 0.006 ? `Discount ${pct}%` : "Discount";
}

export function day(iso: string | null): string {
  if (!iso) return "";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

/** For a list, where the weekday would push out the bill number. */
export function shortDay(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** GET or POST; the result, or the sentence to show. ``keepalive`` sends it even if the
 *  page is closing. */
export async function call<T>(
  path: string,
  body?: unknown,
  keepalive = false
): Promise<{ data: T; error?: undefined } | { data?: undefined; error: string }> {
  try {
    const res = await fetch(
      path,
      body === undefined
        ? { cache: "no-store" }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
            keepalive,
          }
    );
    const json = await res.json().catch(() => null);
    if (res.ok) return { data: json as T };
    return { error: extractFrappeError(json ?? {}) ?? `The request could not be completed (${res.status}). Try again.` };
  } catch {
    return { error: "Could not reach the server. Check the connection and try again." };
  }
}
