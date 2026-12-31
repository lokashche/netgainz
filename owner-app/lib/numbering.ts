// How document numbers are written. The server makes the real ones; this is the preview.

export type Restart = "Never" | "Month" | "Quarter" | "Financial year" | "Calendar year";

export type NumberFormat = {
  document: string;
  prefix: string;
  suffix: string;
  digits: number;
  leading_zeros: 0 | 1;
  restart: Restart;
  next: number;
  example: string;
  /** The month the financial year starts in. */
  year_starts: number;
  /** Invoices or credit notes of this financial year with a number in an earlier format. */
  waiting: number;
};

/** What renumbering existing documents would do; nothing is changed yet. */
export type Renumbering = {
  start: string;
  earliest: string;
  first: number;
  /** How many of the changes are dated before this month. */
  earlier_months: number;
  changes: { old: string; new: string; date: string; customer_name: string; total: number }[];
};

export const many = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

/** GST allows an invoice number this many characters. */
export const LONGEST = 16;

export const RESTARTS: { key: Restart; label: string }[] = [
  { key: "Financial year", label: "Every financial year" },
  { key: "Calendar year", label: "Every calendar year" },
  { key: "Quarter", label: "Every quarter" },
  { key: "Month", label: "Every month" },
  { key: "Never", label: "Never" },
];

const two = (n: number) => String(n % 100).padStart(2, "0");

function dateParts(on: Date, yearStarts: number): [string, string, string][] {
  const month = on.getMonth() + 1;
  const first = month >= yearStarts ? on.getFullYear() : on.getFullYear() - 1;
  return [
    ["{FY}", yearStarts === 1 ? two(first) : `${two(first)}-${two(first + 1)}`, "Financial year"],
    ["{YYYY}", String(on.getFullYear()), "Year"],
    ["{YY}", two(on.getFullYear()), "Year"],
    ["{MM}", two(month), "Month"],
  ];
}

/** What can be put in a prefix or suffix, with what it shows today. */
export const parts = (yearStarts: number) => dateParts(new Date(), yearStarts).map(([word, now, label]) => ({ word, label: `${label} (${now})` }));

export function write(f: Pick<NumberFormat, "prefix" | "suffix" | "digits" | "leading_zeros" | "year_starts">, count: number, on: Date): string {
  const dated = (text: string) =>
    dateParts(on, f.year_starts).reduce((t, [word, now]) => t.replaceAll(word, now), text.replace(/\s/g, ""));
  const number = f.leading_zeros ? String(count).padStart(f.digits, "0") : String(count);
  return `${dated(f.prefix)}${number}${dated(f.suffix)}`;
}

/** The first day the count goes back to 1; null when it never does. */
export function restartsOn(restart: Restart, yearStarts: number): Date | null {
  const now = new Date();
  const [y, m] = [now.getFullYear(), now.getMonth()];
  if (restart === "Month") return new Date(y, m + 1, 1);
  if (restart === "Quarter") return new Date(y, m - (m % 3) + 3, 1);
  if (restart === "Calendar year") return new Date(y + 1, 0, 1);
  if (restart === "Financial year") return new Date(m + 1 >= yearStarts ? y + 1 : y, yearStarts - 1, 1);
  return null;
}
