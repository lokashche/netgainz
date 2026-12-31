// The reports of a business that buys and sells goods, in its own words.

import { extractFrappeError } from "./frappe";

/** How a report is drawn: figures under headings, money through one account, every entry,
 * or who owes. ``asOn`` reports are true on a day; the others cover a period. */
export type ReportKind = "statement" | "money" | "entries" | "owed";
export type ReportInfo = { key: string; label: string; what: string; kind: ReportKind; asOn?: boolean };

export const REPORTS: ReportInfo[] = [
  { key: "profit_and_loss", label: "Profit & Loss", what: "Sales, costs and what is left", kind: "statement" },
  { key: "balance_sheet", label: "Balance Sheet", what: "What the business owns and owes", kind: "statement", asOn: true },
  { key: "cash_flow", label: "Cash Flow", what: "Why cash went up or down", kind: "statement" },
  { key: "cash_book", label: "Cash Book", what: "Cash received and paid", kind: "money" },
  { key: "bank_book", label: "Bank Book", what: "UPI, card and bank transfers", kind: "money" },
  { key: "general_ledger", label: "Day Book", what: "Every entry in the accounts, by date", kind: "entries" },
  { key: "receivables", label: "Receivables by age", what: "Unpaid invoices, by days overdue", kind: "owed", asOn: true },
];

export type ReportRow = Record<string, string | number | null> & { _indent: number; _against?: string | null };
export type ReportData = { columns: { fieldname: string; label: string }[]; rows: ReportRow[] };

/** ERPNext's headings, as an owner would say them. */
const PLAIN: Record<string, string> = {
  "Total Income (Credit)": "Total income",
  "Total Expense (Debit)": "Total expenses",
  "Profit for the year": "Profit",
  "Loss for the year": "Loss",
  "Application of Funds (Assets)": "Assets",
  "Source of Funds (Liabilities)": "Liabilities",
  "Total Asset (Debit)": "Total assets",
  "Total Liability (Credit)": "Total liabilities",
  "Total Equity (Credit)": "Total equity",
  "Provisional Profit / Loss (Credit)": "Profit so far",
  "Total (Credit)": "Total liabilities and profit",
};
const ENTRY: Record<string, string> = {
  "Sales Invoice": "Invoice",
  "Purchase Invoice": "Bill",
  "Payment Entry": "Payment",
  "Journal Entry": "Entry",
  "Stock Reconciliation": "Stock count",
};
/** "Debtors - UPD" is "Debtors": the letters are the company's own. */
export const accountName = (name: unknown) => {
  const text = String(name ?? "");
  return PLAIN[text] ?? text.replace(/ - [A-Z0-9]{1,8}$/, "");
};
export const entryName = (type: unknown) => ENTRY[String(type ?? "")] ?? String(type ?? "");

// ── dates, as the shop's own calendar has them ─────────────────────────────
export const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export type Period = { from: string; to: string };
/** The day the financial year of ``to`` began. */
export function yearStart(to: string): string {
  const [y, m] = to.split("-").map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
}
export function periods(now = new Date()): { key: string; label: string; period: Period }[] {
  const y = now.getFullYear();
  const m = now.getMonth();
  const today = iso(now);
  return [
    { key: "month", label: "This month", period: { from: iso(new Date(y, m, 1)), to: today } },
    { key: "last", label: "Last month", period: { from: iso(new Date(y, m - 1, 1)), to: iso(new Date(y, m, 0)) } },
    { key: "year", label: "This year", period: { from: yearStart(today), to: today } },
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
