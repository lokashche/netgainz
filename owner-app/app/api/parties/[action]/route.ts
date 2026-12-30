import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";

type Params = { params: Promise<{ action: string }> };

/** What each address reads, and the name its ``?name=`` goes by. */
const READS: Record<string, [string, string?]> = {
  home: ["parties.home"],
  customers: ["parties.customers"],
  customer: ["parties.customer", "name"],
  people: ["parties.people"],
  "supplier-names": ["purchases.list_suppliers"],
  purchases: ["purchases.overview"],
  purchase: ["purchases.get_bill", "bill"],
  supplier: ["purchases.supplier", "name"],
  opening: ["opening.get", "name"],
};
const ACTIONS: Record<string, string> = {
  collect: "parties.collect",
  pay: "purchases.pay",
  "cancel-bill": "purchases.cancel_bill",
  reverse: "payments.reverse",
  count: "goods.set_count",
  save: "parties.save_party",
  "opening-add": "opening.add",
  "opening-cancel": "opening.cancel",
};
const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

export async function GET(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(READS, action)) return notFound();
  const [method, key] = READS[action];
  const name = req.nextUrl.searchParams.get("name");
  return relay(method, undefined, key && name ? `?${key}=${encodeURIComponent(name)}` : "");
}

export async function POST(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(ACTIONS, action)) return notFound();
  return relay(ACTIONS[action], req);
}
