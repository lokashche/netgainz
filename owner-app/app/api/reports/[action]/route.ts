import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { relayFile, reportError } from "@/lib/relay";
import { getSession } from "@/lib/session";

type Params = { params: Promise<{ action: string }> };

const NOT_MADE = "The file could not be created. Try again.";
const FILES: Record<string, string> = {
  "gst-excel": "accounting.gst_report.excel",
  "gst-portal": "accounting.gst_report.portal_file",
  pack: "accounting.financial_reports.accountant_pack",
};
const READS: Record<string, string> = {
  gst: "accounting.gst_report.month",
  books: "accounting.financial_reports.get_financial_report",
  overview: "accounting.statements.overview",
  profit_and_loss: "accounting.statements.profit_and_loss",
  entries: "accounting.statements.entries",
  balance_sheet: "accounting.statements.balance_sheet",
  cash_flow: "accounting.statements.cash_flow",
  receivables: "accounting.statements.receivables",
};

/** The accounts and the GST of the whole business, for whoever the backend lets see them. */
export async function GET(req: NextRequest, { params }: Params) {
  const { action } = await params;
  const asked = new URLSearchParams();
  for (const key of ["month", "report", "start", "end", "periodicity", "on", "compare", "account"]) {
    const value = req.nextUrl.searchParams.get(key);
    if (value) asked.set(key, value);
  }
  const query = asked.size ? `?${asked}` : "";
  if (Object.hasOwn(FILES, action)) return relayFile(FILES[action], query, NOT_MADE);
  if (!Object.hasOwn(READS, action)) return NextResponse.json({ error: "Not found" }, { status: 404 });

  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Your session has expired. Sign in again." }, { status: 401 });
  }
  const { data, status } = await frappeRequest<{ message?: unknown; exc_type?: string }>(
    `api/method/netgainz.net_gainz.${READS[action]}${query}`,
    { sessionCookie: session.frappeCookies }
  );
  if (status === 200 && data?.message) return NextResponse.json(data.message);
  const error = reportError(data, "The report could not be loaded. Try again.");
  return NextResponse.json({ error }, { status: status === 200 ? 502 : status });
}
