// Shared by the Bills screens.

export type BillRow = {
  name: string;
  customer_name: string;
  date: string;
  bill_no: string;
  /** What it was called before the owner renumbered it. */
  earlier_number: string | null;
  total: number;
  balance: number;
  cancelled: boolean;
  returned: number;
  /** Owed from before the app was used; not a sale. */
  opening: boolean;
};

export type BillsOverview = {
  month: { bills: number; billed: number; collected: number };
  today: { bills: number; billed: number };
  to_collect: { bills: number; amount: number };
  days: { day: string; billed: number }[];
  bills: BillRow[];
};

export type BillOptions = {
  gst_rates: number[];
  new_item: { gst_rate: number; gst_hsn_code: string };
  customers: { name: string; customer_name: string; mobile_no: string | null; gstin: string | null; credit?: number; last?: string | null }[];
};

export type NewLine = { goods: string; label: string; qty: number; price: string; gst: number };
