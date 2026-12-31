"use client";

// One report from the accounts, drawn for a phone, or the accountant's Excel file.

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Back, Choices, Empty, List, ListRow, Loading, Problem, Sum, Title } from "@/app/components/kit";
import { call, rs, shortDay } from "@/lib/orders";
import {
  accountName,
  entryName,
  iso,
  periods,
  REPORTS,
  saveFile,
  yearStart,
  type Period,
  type ReportData,
  type ReportRow,
} from "@/lib/reports";

const num = (v: unknown) => Number(v ?? 0) || 0;
const AGES = [
  ["range1", "Up to 30 days"],
  ["range2", "31 to 60 days"],
  ["range3", "61 to 90 days"],
  ["range4", "91 to 120 days"],
  ["range5", "Over 120 days"],
] as const;
/** Entries drawn at a time; a busy month has thousands. */
const STEP = 50;

function Statement({ data, asOn }: { data: ReportData; asOn?: boolean }) {
  const label = data.columns[0].fieldname;
  // A column for each twelve months: a balance is the last one, anything else is their sum.
  const columns = data.columns.slice(asOn ? -1 : 1).map((c) => c.fieldname);
  const figure = (r: ReportRow) =>
    columns.every((c) => r[c] === null || r[c] === undefined) ? null : columns.reduce((s, c) => s + num(r[c]), 0);
  return (
    <div className="ng-card py-2">
      {data.rows.map((r, i) => {
        const head = r._indent === 0;
        const amount = figure(r);
        const total = head && /^(Total|Profit|Loss|Provisional|Net)/.test(String(r[label]));
        return (
          <div
            key={i}
            className={`flex justify-between items-baseline gap-3 pr-4 py-1.5 text-[15px] ${
              total ? "mb-2 pb-2.5 border-b border-[#29352F] last:mb-0 last:pb-1.5 last:border-0" : ""
            } ${head ? "text-[#E6EDEA] font-medium" : "text-[#C9D5CF]"}`}
            style={{ paddingLeft: 16 + r._indent * 14 }}
          >
            <span className="min-w-0 break-words">{accountName(r[label])}</span>
            {amount !== null && <span className="ng-fig whitespace-nowrap">{rs(amount)}</span>}
          </div>
        );
      })}
    </div>
  );
}

function More({ shown, all, onMore }: { shown: number; all: number; onMore: () => void }) {
  if (shown >= all) return null;
  return (
    <button type="button" className="ng-btn ng-btn-secondary" onClick={onMore}>
      Show more ({all - shown} left)
    </button>
  );
}

/** Cash or bank: what came in, what went out, and what was left after each. */
function MoneyBook({ rows }: { rows: ReportRow[] }) {
  const [shown, setShown] = useState(STEP);
  const lines = rows.filter((r) => r.voucher_no);
  const summary = (name: string) => rows.find((r) => !r.voucher_no && String(r.account).startsWith(name));
  const total = summary("Total");
  return (
    <>
      <dl className="ng-hero p-5 flex flex-col gap-2">
        <Sum label="Opening balance" value={rs(num(summary("Opening")?.balance))} />
        <Sum label="Received" value={rs(num(total?.debit))} tone="text-[#34D399]" />
        <Sum label="Paid" value={rs(num(total?.credit))} />
        <Sum strong label="Closing balance" value={rs(num(summary("Closing")?.balance))} />
      </dl>
      {lines.length > 0 && (
        <List>
          {lines.slice(0, shown).map((r, i) => {
            const into = num(r.debit) >= num(r.credit);
            return (
              <ListRow
                key={i}
                title={(r._against ?? "").split(", ").map(accountName).filter(Boolean).join(", ") || entryName(r.voucher_type)}
                sub={`${shortDay(String(r.posting_date))} · ${into ? "Received" : "Paid"}`}
                right={
                  <span className={into ? "text-[#34D399]" : ""}>
                    {into ? "+" : "−"}
                    {rs(Math.abs(num(r.debit) - num(r.credit)))}
                  </span>
                }
                under={`Balance ${rs(num(r.balance))}`}
              />
            );
          })}
        </List>
      )}
      <More shown={shown} all={lines.length} onMore={() => setShown(shown + STEP)} />
    </>
  );
}

/** Every entry, its two sides together. */
function DayBook({ rows }: { rows: ReportRow[] }) {
  const [shown, setShown] = useState(STEP);
  const entries = new Map<string, ReportRow[]>();
  for (const r of rows) {
    if (!r.voucher_no) continue;
    const key = `${r.posting_date} ${r.voucher_no}`;
    entries.set(key, [...(entries.get(key) ?? []), r]);
  }
  const all = [...entries.entries()];
  return (
    <>
      {all.slice(0, shown).map(([key, lines]) => (
        <section key={key} className="ng-card px-4 py-3">
          <h2 className="text-[15px] font-medium text-[#E6EDEA]">
            {entryName(lines[0].voucher_type)} {lines[0].voucher_no}
          </h2>
          <p className="text-sm text-[#9CAAA4]">
            {[shortDay(String(lines[0].posting_date)), lines.find((l) => l.party)?.party].filter(Boolean).join(" · ")}
          </p>
          <table className="w-full mt-2 text-[15px]">
            <thead className="text-sm text-[#9CAAA4]">
              <tr>
                <th scope="col" className="text-left font-normal">
                  <span className="sr-only">Account</span>
                </th>
                <th scope="col" className="text-right font-normal">Debit</th>
                <th scope="col" className="text-right font-normal">Credit</th>
              </tr>
            </thead>
            <tbody>
              {[...lines]
                .sort((a, b) => num(b.debit) - num(a.debit))
                .map((l, i) => (
                  <tr key={i} className="text-[#C9D5CF] align-baseline">
                    <td className="py-1 pr-2">{accountName(l.account)}</td>
                    <td className="ng-fig text-right whitespace-nowrap w-[92px]">{num(l.debit) ? rs(num(l.debit)) : ""}</td>
                    <td className="ng-fig text-right whitespace-nowrap w-[92px]">{num(l.credit) ? rs(num(l.credit)) : ""}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </section>
      ))}
      <More shown={shown} all={all.length} onMore={() => setShown(shown + STEP)} />
    </>
  );
}

function Owed({ rows }: { rows: ReportRow[] }) {
  const age = (r: ReportRow) => AGES.find(([key]) => num(r[key]) !== 0)?.[1];
  const total = rows.reduce((s, r) => s + num(r.outstanding), 0);
  return (
    <>
      <dl className="ng-hero p-5 flex flex-col gap-2">
        {AGES.map(([key, label]) => {
          const sum = rows.reduce((s, r) => s + num(r[key]), 0);
          return sum ? <Sum key={key} label={label} value={rs(sum)} /> : null;
        })}
        <Sum strong label="Total" value={rs(total)} />
      </dl>
      <List>
        {rows.map((r, i) => (
          <ListRow
            key={i}
            mark={String(r.party ?? "")}
            title={String(r.party ?? "")}
            sub={num(r.outstanding) < 0 ? "Advance or credit held" : `${shortDay(String(r.posting_date))} · ${r.voucher_no}`}
            right={rs(num(r.outstanding))}
            under={num(r.outstanding) < 0 ? undefined : age(r)}
            tone={num(r.range1) > 0 ? "muted" : "due"}
          />
        ))}
      </List>
    </>
  );
}

export default function ReportPage() {
  const key = useParams<{ report: string }>().report;
  const pack = key === "pack";
  const info = REPORTS.find((r) => r.key === key);
  const [choices] = useState(() => periods());
  const [period, setPeriod] = useState<Period>(() => (pack ? choices[1].period : choices[0].period));
  const [found, setFound] = useState<{ query: string; data?: ReportData; error?: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const from = info?.asOn ? (period.to ? yearStart(period.to) : "") : period.from;
  const wrong = !from || !period.to ? "Select the dates." : from > period.to ? "The first date is after the last one." : null;
  const query = `start=${from}&end=${period.to}&periodicity=Yearly`;
  const asks = !!info && !wrong;

  useEffect(() => {
    if (!asks) return;
    let alive = true;
    void call<ReportData>(`/api/reports/books?report=${key}&${query}`).then((res) => {
      if (alive) setFound({ query, data: res.data, error: res.error });
    });
    return () => {
      alive = false;
    };
  }, [asks, key, query]);

  if (!info && !pack) {
    return (
      <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
        <Back href="/reports" label="Reports" />
        <Problem>Report not found.</Problem>
      </div>
    );
  }

  const { data, error } = found?.query === query ? found : {};
  const picked = choices.find((c) => c.period.from === period.from && c.period.to === period.to)?.key ?? null;
  const name = `${key.replaceAll("_", "-")}-${info?.asOn ? period.to : `${from}-to-${period.to}`}`;

  async function save() {
    setSaving(true);
    setProblem(
      pack
        ? await saveFile(`/api/reports/pack?start=${from}&end=${period.to}`, `accounts-${from}-to-${period.to}.xlsx`)
        : await saveFile(
            `/api/financial-reports/csv?report=${key}&from=${from}&to=${period.to}&periodicity=Yearly`,
            `${name}.csv`
          )
    );
    setSaving(false);
  }

  const date = (label: string, value: string, set: (v: string) => void) => (
    <label className="min-w-0">
      <span className="ng-label">{label}</span>
      <input type="date" className="ng-input" value={value} max={iso(new Date())} onChange={(e) => set(e.target.value)} />
    </label>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Back href="/reports" label="Reports" />
      <Title>{pack ? "Accountant pack" : info!.label}</Title>
      {info?.asOn ? (
        date("As on", period.to, (to) => setPeriod({ ...period, to }))
      ) : (
        <>
          <Choices
            label="Period"
            items={choices}
            on={picked}
            onPick={(k) => setPeriod(choices.find((c) => c.key === k)!.period)}
          />
          <div className="grid grid-cols-2 gap-3">
            {date("From", period.from, (v) => setPeriod({ ...period, from: v }))}
            {date("To", period.to, (to) => setPeriod({ ...period, to }))}
          </div>
        </>
      )}
      <Problem>{wrong}</Problem>

      {pack && (
        <>
          <p className="px-1 text-[15px] text-[#9CAAA4]">
            One Excel file with Profit &amp; Loss, Balance Sheet, Cash Flow, Trial Balance and Day Book for these dates.
          </p>
          <button type="button" className="ng-btn ng-btn-primary" disabled={saving || !!wrong} onClick={() => void save()}>
            {saving ? "Preparing…" : "Download Excel"}
          </button>
        </>
      )}
      {info && !wrong && (
        <>
          <Problem>{error}</Problem>
          {!data && !error && <Loading />}
          {data &&
            (data.rows.some((r) => info.kind !== "entries" || r.voucher_no) ? (
              <>
                {info.kind === "statement" && <Statement data={data} asOn={info.asOn} />}
                {info.kind === "money" && <MoneyBook key={query} rows={data.rows} />}
                {info.kind === "entries" && <DayBook key={query} rows={data.rows} />}
                {info.kind === "owed" && <Owed rows={data.rows} />}
                <button type="button" className="ng-btn ng-btn-secondary" disabled={saving} onClick={() => void save()}>
                  {saving ? "Preparing…" : "Download for Excel"}
                </button>
              </>
            ) : (
              <Empty title={info.kind === "owed" ? "Nothing is owed" : "No entries"}>
                {info.kind === "owed" ? "Every invoice is paid." : "There are no entries for these dates."}
              </Empty>
            ))}
        </>
      )}
      <Problem>{problem}</Problem>
    </div>
  );
}
