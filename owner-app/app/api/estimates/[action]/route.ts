import { NextRequest, NextResponse } from "next/server";
import { relay, relayFile } from "@/lib/relay";

type Params = { params: Promise<{ action: string }> };

/** Each with the one thing it is asked about. */
const READS: Record<string, [method: string, about?: string]> = {
  list: ["estimates.list_estimates"],
  drafts: ["estimates.drafts", "kind"],
  one: ["estimates.get", "name"],
  html: ["estimates.html", "name"],
};
const ACTIONS: Record<string, string> = {
  save: "estimates.save_estimate",
  close: "estimates.close",
  draft: "estimates.save_draft",
  discard: "estimates.discard_draft",
};

const notFound = () => NextResponse.json({ error: "Not found" }, { status: 404 });

export async function GET(req: NextRequest, { params }: Params) {
  const { action } = await params;
  const asked = (key?: string) => (key ? `?${key}=${encodeURIComponent(req.nextUrl.searchParams.get(key) ?? "")}` : "");
  if (action === "pdf") return relayFile("operations.estimates.pdf", asked("name"), "The estimate PDF could not be created.");
  if (!Object.hasOwn(READS, action)) return notFound();
  const [method, about] = READS[action];
  return relay(method, undefined, asked(about));
}

export async function POST(req: NextRequest, { params }: Params) {
  const { action } = await params;
  if (!Object.hasOwn(ACTIONS, action)) return notFound();
  return relay(ACTIONS[action], req);
}
