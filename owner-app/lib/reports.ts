// The reports of a business that buys and sells goods, in its own words.

import { extractFrappeError } from "./frappe";

/** A report that covers a period, unless it is true on one day (``asOn``). */
export type ReportInfo = { key: string; label: string; what: string; asOn?: boolean };

export const REPORTS: ReportInfo[] = [
  { key: "profit_and_loss", label: "Profit & Loss", what: "Sales, costs and net profit" },
  { key: "balance_sheet", label: "Balance Sheet", what: "What the business owns and owes", asOn: true },
  { key: "cash_flow", label: "Cash Flow", what: "Why cash and bank balances changed" },
  { key: "general_ledger", label: "Day Book", what: "Every entry, with debit and credit" },
  { key: "cash_book", label: "Cash Book", what: "Cash received and paid" },
  { key: "bank_book", label: "Bank Book", what: "UPI, card and bank transfers" },
  { key: "receivables", label: "Receivables by age", what: "Unpaid invoices, by days overdue", asOn: true },
];

// ── what the server sends ──────────────────────────────────────────────────
/** The Cash Book, Bank Book and Day Book, line by line as the accounts have them. */
export type BookRow = Record<string, string | number | null> & { _against?: string | null };
export type Book = { rows: BookRow[] };

export type ProfitLine = {
  id: string;
  account: string;
  group: "sales" | "cost" | "other_income" | "expenses";
  /** One for each period. */
  amounts: number[];
};
export type Profit = {
  /** The dates asked for, then the month before when it was asked for too. */
  periods: { start: string; end: string }[];
  accounts: ProfitLine[];
  totals: Record<ProfitLine["group"] | "gross" | "net", number[]>;
  /** The cost of goods holds things bought but not kept in stock, such as packing. */
  has_unstocked: boolean;
};
export type BalanceLine = { account: string; amount: number; opens: string | null };
export type Balances = {
  assets: BalanceLine[];
  liabilities: BalanceLine[];
  capital: BalanceLine[];
  profit: number;
  total_assets: number;
  total_liabilities: number;
  total_capital: number;
  total_both: number;
  has_opening: boolean;
};
export type CashFlow = {
  lines: { line: string; amount: number }[];
  net: number;
  opening: number;
  closing: number;
};
type Owed = { customer: string; customer_name: string; number: string; date: string; amount: number };
export type Receivables = {
  ages: { up_to: number | null; amount: number }[];
  total: number;
  held: number;
  net: number;
  unpaid: (Owed & { due: string; overdue: number })[];
  /** ``advance`` for money paid ahead; the rest are credit notes. */
  credits: (Owed & { advance: boolean })[];
};
export type EntryRow = {
  date: string;
  type: string;
  number: string | null;
  who: string | null;
  href: string | null;
  amount: number;
};
export type Entries = {
  account: string;
  /** Sales and what the goods cost; an expense is the whole amount paid. */
  without_gst: boolean;
  months: { month: string; total: number; rows: EntryRow[] }[];
};
export type Overview = {
  profit: Profit;
  receivables: { amount: number; customers: number };
  payables: { amount: number; bills: number };
  cash: number;
  bank: number;
  stock: number;
};

// ── the accounts' own names, as an owner would say them ────────────────────
const ACCOUNT: Record<string, string> = {
  "Goods Sales": "Sales",
  "Cost of Goods Sold": "Cost of goods sold",
  "Stock Adjustment": "Stock shortage",
  "Round Off": "Rounding",
  Debtors: "Receivables",
  Creditors: "Payables",
  Cash: "Cash in hand",
  "Bank Account": "Bank",
  "Stock In Hand": "Stock",
  "Owner's Drawings": "Owner's drawings",
  "Temporary Opening": "Opening capital",
  "Input Tax CGST": "CGST on purchases",
  "Input Tax SGST": "SGST on purchases",
  "Input Tax IGST": "IGST on purchases",
  "Output Tax CGST": "CGST on sales",
  "Output Tax SGST": "SGST on sales",
  "Output Tax IGST": "IGST on sales",
};
const MOVED: Record<string, string> = {
  "Net Change in Accounts Receivable": "Receivables, less advances",
  "Net Change in Accounts Payable": "Payables",
  "Net Change in Inventory": "Stock",
  "Net Change in GST and other balances": "GST and other balances",
  "Net Change in Fixed Asset": "Equipment and other assets",
  "Net Change in Equity": "Owner's capital and drawings",
};
const ENTRY: Record<string, string> = {
  "Sales Invoice": "Invoice",
  "Purchase Invoice": "Bill",
  "Payment Entry": "Payment",
  "Journal Entry": "Journal entry",
  "Stock Reconciliation": "Stock count",
};
export const accountName = (name: string) => ACCOUNT[name] ?? name;
/** The books write "Debtors - UPD": the letters are the company's own. */
export const bookName = (name: unknown) => accountName(String(name ?? "").replace(/ - [A-Z0-9]{1,8}$/, ""));
/** On the Balance Sheet, where what a customer paid ahead is taken off what others owe. */
export const balanceName = (name: string) => (name === "Debtors" ? "Receivables, less advances" : accountName(name));
/** A line of the Cash Flow: a balance that went up or down, or an account of its own. */
export const cashLine = (name: string) => MOVED[name] ?? accountName(name);
/** What the goods cost, line by line, for the two screens that show it. */
export function costLines({ accounts, totals }: Profit): { id?: string; label: string; amounts: number[] }[] {
  const lines = accounts.filter((a) => a.group === "cost");
  if (!lines.length) return [{ label: "Cost of goods sold", amounts: totals.cost }];
  return lines.map((a) => ({ id: a.id, label: accountName(a.account), amounts: a.amounts }));
}
export const UNSTOCKED = "Packing and other items not kept in stock are counted in the month they were bought.";
export const entryName = (type: unknown) => ENTRY[String(type ?? "")] ?? String(type ?? "");
export const ageName = (upTo: number | null) =>
  upTo === null ? "Over 90 days overdue" : upTo === 0 ? "Not due" : `${upTo - 29} to ${upTo} days overdue`;

// ── dates, as the shop's own calendar has them ─────────────────────────────
export const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export type Period = { from: string; to: string };
/** The day the financial year of ``to`` began. */
export function yearStart(to: string): string {
  const [y, m] = to.split("-").map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
}
/** "FY 2026-27", as a tax return names it. */
export function yearName(day: string): string {
  const from = Number(yearStart(day).slice(0, 4));
  return `FY ${from}-${String(from + 1).slice(2)}`;
}
export const monthEnd = (day: string) => {
  const [y, m] = day.split("-").map(Number);
  return iso(new Date(y, m, 0));
};
export const isDay = (text: string | null): text is string =>
  !!text && /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text));
export const monthOf = (day: string) => new Date(`${day}T00:00:00`).toLocaleDateString("en-IN", { month: "long" });
export function periods(now = new Date()): { key: string; label: string; period: Period }[] {
  const y = now.getFullYear();
  const m = now.getMonth();
  const today = iso(now);
  const month = iso(new Date(y, m, 1));
  const year = { key: "year", label: yearName(today), period: { from: yearStart(today), to: today } };
  return [
    { key: "month", label: "This month", period: { from: month, to: today } },
    { key: "last", label: "Last month", period: { from: iso(new Date(y, m - 1, 1)), to: iso(new Date(y, m, 0)) } },
    // In April the year so far is this month.
    ...(year.period.from === month ? [] : [year]),
  ];
}
export const monthKey = (d: Date) => iso(d).slice(0, 7);
export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  return monthKey(new Date(y, m - 1 + by, 1));
}
export function monthName(month: string): string {
  return new Date(`${month}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

// ── GST for a month ────────────────────────────────────────────────────────
export type Tax = { taxable: number; cgst: number; sgst: number; igst: number };
export type GstSale = Tax & {
  section: "registered" | "unregistered" | "credit_notes" | "no_gst" | "other";
  number: string;
  date: string;
  party: string;
  credit_note: boolean;
  /** The sale it opens, when it was made here. */
  order: string | null;
};
export type GstBill = Tax & { name: string; number: string; party: string; date: string; entered: string };
export type GstHsn = Tax & { hsn: string; unit: string; qty: number; rate: number; registered: boolean };
export type GstMonth =
  | { month: string; registered: false }
  | {
      month: string;
      registered: true;
      sales: GstSale[];
      sales_total: Tax;
      hsn: GstHsn[];
      purchases: GstBill[];
      purchases_total: Tax;
    };

export const gstOf = (t: Tax) => t.cgst + t.sgst + t.igst;
export function sumTax(rows: Tax[]): Tax {
  const out = { taxable: 0, cgst: 0, sgst: 0, igst: 0 };
  for (const r of rows) {
    out.taxable += r.taxable;
    out.cgst += r.cgst;
    out.sgst += r.sgst;
    out.igst += r.igst;
  }
  return out;
}

/** Fetch a file and save it on this device; the sentence to show when it cannot be made. */
export async function saveFile(path: string, name: string): Promise<string | null> {
  try {
    const res = await fetch(path, { cache: "no-store" });
    if (!res.ok) return extractFrappeError(await res.json().catch(() => ({}))) ?? "The file could not be created. Try again.";
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    return null;
  } catch {
    return "Could not reach the server. Check the connection and try again.";
  }
}
