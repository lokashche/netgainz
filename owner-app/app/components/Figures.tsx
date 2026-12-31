// Figures under headings: names on the left, one column of amounts for each period.

import Link from "next/link";
import { rs } from "@/lib/orders";

export type FigureRow = {
  label: string;
  /** None at all for a heading; a null leaves one column empty. */
  amounts?: (number | null)[];
  /** Opens what the amount is made of. */
  href?: string;
  look?: "total" | "result";
};

const COLUMNS = ["", "grid-cols-[minmax(0,1fr)_auto]", "grid-cols-[minmax(0,1fr)_auto_auto]"];

export function Figures({
  name,
  heads,
  rows,
  bare,
  compared,
}: {
  name: string;
  heads?: string[];
  rows: FigureRow[];
  /** Already inside a card. */
  bare?: boolean;
  /** The second column is an earlier period, shown quieter. */
  compared?: boolean;
}) {
  const columns = Math.max(1, ...rows.map((r) => r.amounts?.length ?? 0));
  // Rows to tap are taller; the others keep in step with them.
  const tall = rows.some((r) => r.href) ? "min-h-[44px] !items-center" : "";
  const line = "relative col-span-full grid grid-cols-subgrid items-baseline";
  return (
    <div role="table" aria-label={name} className={`grid gap-x-4 ${COLUMNS[columns]} ${bare ? "" : "ng-card overflow-hidden py-2"}`}>
      {heads && (
        <div role="row" className={`${line} text-sm text-[#9CAAA4] pb-1 ${bare ? "" : "px-4 pt-1"}`}>
          <span role="columnheader">
            <span className="sr-only">Account</span>
          </span>
          {heads.map((h) => (
            <span key={h} role="columnheader" className="text-right">
              {h}
            </span>
          ))}
        </div>
      )}
      {rows.map((r, i) => {
        const look =
          r.look === "result"
            ? "text-[17px] text-[#E6EDEA] font-medium border-t border-[#29352F] mt-1.5 pt-2.5 pb-1.5"
            : r.look === "total"
              ? `text-[15px] text-[#E6EDEA] font-medium py-1.5 ${tall}`
              : r.amounts
                ? `text-[15px] text-[#C9D5CF] py-1.5 ${tall}`
                : "text-sm text-[#9CAAA4] pt-3 pb-0.5";
        return (
          <div
            key={i}
            role="row"
            className={`${line} ${bare ? "" : "px-4"} ${look} ${r.href ? "hover:bg-[#E6EDEA]/[0.03] active:bg-[#E6EDEA]/[0.06]" : ""}`}
          >
            <span role={r.amounts ? "rowheader" : "cell"} className={`min-w-0 break-words ${r.amounts ? "" : "col-span-full"}`}>
              {r.href ? (
                <Link href={r.href} className="after:absolute after:inset-0">
                  {r.label}
                  <span aria-hidden="true" className="text-[#9CAAA4]">
                    {"\u00a0"}›
                  </span>
                </Link>
              ) : (
                r.label
              )}
            </span>
            {r.amounts?.map((a, n) => (
              <span key={n} role="cell" className={`ng-fig text-right whitespace-nowrap ${n && compared ? "text-[#9CAAA4]" : ""}`}>
                {a !== null && rs(a)}
              </span>
            ))}
          </div>
        );
      })}
    </div>
  );
}

/** What the figures above count, and what they leave out. */
export function Notes({ children }: { children: React.ReactNode }) {
  return <p className="px-1 text-sm text-[#9CAAA4]">{children}</p>;
}
