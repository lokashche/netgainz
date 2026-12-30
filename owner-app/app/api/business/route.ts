import type { NextRequest } from "next/server";
import { relay } from "@/lib/relay";

/** What the business puts on its bills. */
export async function GET() {
  return relay("business.details");
}

export async function POST(req: NextRequest) {
  return relay("business.save_details", req);
}
