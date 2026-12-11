import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import type { BookingQuote } from "@/lib/types";

/**
 * What a slot costs on the rate card, and whether it is already taken — asked
 * while the desk is still filling the form, so a clash shows before Save.
 */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const sp = req.nextUrl.searchParams;
  const query = ["facility", "booking_date", "start_time", "duration_mins"]
    .map((k) => `${k}=${encodeURIComponent(sp.get(k) ?? "")}`)
    .join("&");

  const { data, status } = await frappeRequest<{ message: BookingQuote }>(
    `api/method/netgainz.net_gainz.operations.bookings.quote?${query}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
