import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchParam, currentBranch } from "@/lib/branchScope";
import type { BookingDayView, BookingResult } from "@/lib/types";

const BOOKINGS = "netgainz.net_gainz.operations.bookings";

/**
 * Slot bookings. (`/api/bookings` was already taken by class bookings, so these
 * live under `/api/facility-bookings`.)
 *
 * GET  ?date=YYYY-MM-DD  — the day's sheet: every facility with its bookings.
 * POST                   — take a booking: the invoice, and the advance if one
 *                          is paid, post on the server in the same action.
 */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const date = req.nextUrl.searchParams.get("date");
  const query = [
    date ? `booking_date=${encodeURIComponent(date)}` : "",
    branchParam(await currentBranch(), "&").replace(/^&/, ""),
  ]
    .filter(Boolean)
    .join("&");

  const { data, status } = await frappeRequest<{ message: BookingDayView }>(
    `api/method/${BOOKINGS}.day_view${query ? `?${query}` : ""}`,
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
  const { data, status } = await frappeRequest<{ message: BookingResult }>(
    `api/method/${BOOKINGS}.create_booking`,
    { method: "POST", body, sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
