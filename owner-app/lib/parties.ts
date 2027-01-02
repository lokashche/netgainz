// Customers, suppliers and the owner's day.

import type { BillRow } from "./bills";
import type { OrderRow, Payment } from "./orders";

export type PartyAddress = { line?: string; city?: string; pincode?: string };
/** Where the goods of one sale go, when that is not the customer's own address. */
export type Place = Required<PartyAddress>;

/** Someone who can be picked by name. A gym member is on the list as themselves. */
export type Person = {
  name: string;
  customer_name: string;
  phone: string | null;
  member: string | null;
  member_code: string | null;
};
/** ``what`` it was for and the screen that shows it, when there is one. */
export type CustomerBill = BillRow & { what: string | null; href: string | null };

export type CustomerRow = {
  name: string;
  customer_name: string;
  phone?: string | null;
  owed: number;
  billed: number;
  bills: number;
  /** Empty for someone saved but not billed yet. */
  last: string | null;
  /** Days since the oldest bill still unpaid. */
  oldest_unpaid: number | null;
};
export type Customer = {
  walk_in: boolean;
  /** Set for a gym member, whose details are kept on their member page. */
  member: string | null;
  name: string;
  customer_name: string;
  gstin: string | null;
  mobile_no: string | null;
  address: PartyAddress;
  owed: number;
  /** Held for them from goods they returned. */
  credit: number;
  is_owner: boolean;
  billed: number;
  bills: CustomerBill[];
  /** Whether this login may add what was owed from before. */
  adds_opening: boolean;
  orders: OrderRow[];
};

export type SupplierBill = {
  name: string;
  supplier: string;
  supplier_name: string;
  bill_no: string;
  date: string;
  due_date: string;
  days_left: number;
  total: number;
  balance: number;
  cancelled: boolean;
  opening: boolean;
};
export type SupplierRow = {
  /** Expenses that name them, for a business that does not enter supplier bills. */
  spent?: number;
  phone?: string | null;
  name: string;
  supplier_name: string;
  owed: number;
  bills: number;
  due_date: string | null;
};
export type Purchases = { owed: number; suppliers: SupplierRow[]; bills: SupplierBill[] };
export type Supplier = {
  name: string;
  supplier_name: string;
  gstin: string | null;
  mobile_no: string | null;
  address: PartyAddress;
  owed: number;
  bills: SupplierBill[];
  adds_opening: boolean;
  expenses: { name: string; date: string; category: string; amount: number }[];
};
export type SupplierBillPage = SupplierBill & {
  goods_cost: number;
  gst: number;
  items: { item: string; goods_item?: string; photo?: string | null; qty: number; unit: string; rate: number; amount: number }[];
  payments: Payment[];
  cancel_reason: string | null;
};

export type OpeningBalance = {
  name: string;
  customer: string;
  customer_name: string;
  number: string | null;
  date: string;
  total: number;
  balance: number;
  payments: Payment[];
  cancelled: boolean;
  cancel_reason: string | null;
};

/** A supplier bill by its number, or by what it is when none was printed on it. */
export const billTitle = (b: SupplierBill) =>
  !b.opening ? `Bill ${b.bill_no}` : b.bill_no === "Opening balance" ? b.bill_no : `Opening balance · Bill ${b.bill_no}`;

export type Home = {
  business: string;
  today: { sold: number; bills: number; received: number };
  month: { sold: number; received: number };
  collect: { amount: number; people: number; top: CustomerRow[] };
  deliver: { orders: number; next: OrderRow[] };
  pay: { amount: number; bills: number; next: SupplierBill[] } | null;
  is_owner: boolean;
};

/** When a supplier has to be paid, in the owner's words. */
export function dueText(daysLeft: number): string {
  if (daysLeft < 0) return `Overdue by ${-daysLeft} ${daysLeft === -1 ? "day" : "days"}`;
  if (daysLeft === 0) return "Due today";
  if (daysLeft === 1) return "Due tomorrow";
  return `Due in ${daysLeft} days`;
}
