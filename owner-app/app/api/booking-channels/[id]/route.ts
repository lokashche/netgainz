import { NextRequest, NextResponse } from "next/server";
import { decodeId, frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import type { ChannelStatement, PayoutResult } from "@/lib/types";

const CHANNELS = "netgainz.net_gainz.operations.channels";

type Params = { params: Promise<{ id: string }> };

/** What one app is holding, what went in, and the payouts already recorded. */
export async function GET(_req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId } = await params;
  const { data, status } = await frappeRequest<{ message: ChannelStatement }>(
    `api/method/${CHANNELS}.channel_statement?channel=${encodeURIComponent(decodeId(rawId))}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}

/**
 * Record a payout: what reached the bank, and what the app kept. The app's cut
 * is filed as a pass-through cost, so Profit First's Real Revenue leaves it out.
 */
export async function POST(req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId } = await params;
  let payload: Record<string, unknown> = {};
  try {
    payload = (await req.json()) as Record<string, unknown>;
  } catch {
    payload = {};
  }

  const { data, status } = await frappeRequest<{ message: PayoutResult }>(
    `api/method/${CHANNELS}.record_payout`,
    {
      method: "POST",
      body: JSON.stringify({ ...payload, channel: decodeId(rawId) }),
      sessionCookie: session.frappeCookies,
    }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
