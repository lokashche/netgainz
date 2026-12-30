import { NextRequest } from "next/server";
import { relay } from "@/lib/relay";

/** The suppliers a bill can be from. */
export async function GET() {
  return relay("purchases.list_suppliers");
}

/** A supplier's bill: goods in, GST credit, and what is owed. */
export async function POST(req: NextRequest) {
  return relay("purchases.add_bill", req);
}
