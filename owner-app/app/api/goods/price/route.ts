import type { NextRequest } from "next/server";
import { relay } from "@/lib/relay";

/** Change what one sells for. */
export async function POST(req: NextRequest) {
  return relay("goods.set_price", req);
}
