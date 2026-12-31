import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";

type Params = { params: Promise<{ part: string }> };

const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

/** How each document is numbered. */
export async function GET(_req: NextRequest, { params }: Params) {
  return (await params).part === "numbers" ? relay("numbering.formats") : notFound();
}

export async function POST(req: NextRequest, { params }: Params) {
  const { part } = await params;
  if (part === "numbers") return relay("numbering.save_format", req);
  if (part === "hsn") return relay("business.save_hsn_digits", req);
  return notFound();
}
