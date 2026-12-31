import type { NextRequest } from "next/server";
import { relay } from "@/lib/relay";

/** Change an item's HSN/SAC code. */
export async function POST(req: NextRequest) {
  return relay("goods.set_hsn", req);
}
