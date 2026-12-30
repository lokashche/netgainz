import type { NextRequest } from "next/server";
import { relay } from "@/lib/relay";

/** Everything sold, with what is in stock, promised and free. */
export async function GET() {
  return relay("goods.list_goods");
}

export async function POST(req: NextRequest) {
  return relay("goods.save_goods", req);
}
