import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";
import { extractFrappeError } from "@/lib/frappe";
import { getSession } from "@/lib/session";

type Params = { params: Promise<{ action: string }> };

const READS: Record<string, string> = {
  overview: "bills.overview",
  options: "bills.bill_options",
  html: "bills.bill_html",
};
const ACTIONS: Record<string, string> = {
  create: "bills.create_bill",
  collect: "bills.collect",
  correct: "bills.correct_bill",
  "take-back": "returns.take_back",
  "use-credit": "returns.use_credit",
  "give-back": "returns.give_back",
};

const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

/** The invoice file, passed straight through. */
async function pdf(query: string) {
  const session = await getSession();
  if (!session.frappeCookies) return NextResponse.json({ error: "Your session has expired. Sign in again." }, { status: 401 });
  const res = await fetch(
    `${process.env.FRAPPE_URL}/api/method/netgainz.net_gainz.operations.bills.bill_pdf${query}`,
    { headers: { Cookie: session.frappeCookies }, cache: "no-store" }
  );
  if (!res.ok || !res.headers.get("content-type")?.includes("pdf")) {
    const error = extractFrappeError(await res.json().catch(() => ({})));
    return NextResponse.json({ error: error ?? "The invoice PDF could not be created." }, { status: 502 });
  }
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": res.headers.get("content-disposition") ?? "attachment",
      "Cache-Control": "no-store",
    },
  });
}

export async function GET(req: NextRequest, { params }: Params) {
  const { action } = await params;
  const name = req.nextUrl.searchParams.get("name");
  const note = req.nextUrl.searchParams.get("note");
  const query = name ? `?order=${encodeURIComponent(name)}${note ? `&note=${encodeURIComponent(note)}` : ""}` : "";
  if (action === "pdf") return pdf(query);
  if (!Object.hasOwn(READS, action)) return notFound();
  return relay(READS[action], undefined, query);
}

export async function POST(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(ACTIONS, action)) return notFound();
  return relay(ACTIONS[action], req);
}
