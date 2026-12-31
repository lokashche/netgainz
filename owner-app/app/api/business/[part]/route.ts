import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";

type Params = { params: Promise<{ part: string }> };

const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

/** How each document is numbered, and what renumbering existing ones would change. */
export async function GET(req: NextRequest, { params }: Params) {
  const { part } = await params;
  if (part === "numbers") return relay("numbering.formats");
  if (part === "renumber") return relay("renumbering.preview", undefined, req.nextUrl.search);
  return notFound();
}

export async function POST(req: NextRequest, { params }: Params) {
  const { part } = await params;
  if (part === "numbers") return relay("numbering.save_format", req);
  if (part === "renumber") return relay("renumbering.renumber", req);
  if (part === "hsn") return relay("business.save_hsn_digits", req);
  return notFound();
}
