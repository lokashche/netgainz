import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import type { BookingChannel, BookingChannels } from "@/lib/types";

const CHANNELS = "netgainz.net_gainz.operations.channels";

/**
 * Booking apps — Turf Town, Playo and the like. The customer pays the app, the
 * app pays the business later, less its cut.
 *
 * GET  — every app, with the money it is holding right now.
 * POST — add an app or change its name / usual cut. Saving one sets up the
 *        account its money sits in; nobody opens the accounting screens.
 */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const all = req.nextUrl.searchParams.get("all") === "1" ? "?include_inactive=1" : "";
  const { data, status } = await frappeRequest<{ message: BookingChannels }>(
    `api/method/${CHANNELS}.list_channels${all}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}

export async function POST(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const body = await req.text();
  const { data, status } = await frappeRequest<{ message: BookingChannel }>(
    `api/method/${CHANNELS}.save_channel`,
    { method: "POST", body, sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
