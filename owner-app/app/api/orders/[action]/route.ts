import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";

type Params = { params: Promise<{ action: string }> };

const READS: Record<string, string> = {
  list: "orders.list_orders",
  customers: "orders.list_customers",
  one: "orders.get_order",
};
const ACTIONS: Record<string, string> = {
  create: "orders.create_order",
  change: "orders.change_order",
  deliver: "orders.deliver",
  cost: "orders.add_cost",
  cancel: "orders.cancel_order",
};

const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

export async function GET(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(READS, action)) return notFound();
  const name = req.nextUrl.searchParams.get("name") ?? "";
  return relay(READS[action], undefined, action === "one" ? `?order=${encodeURIComponent(name)}` : "");
}

export async function POST(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(ACTIONS, action)) return notFound();
  return relay(ACTIONS[action], req);
}
