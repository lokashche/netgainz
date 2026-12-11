import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchParam, currentBranch } from "@/lib/branchScope";
import type { BookingReport, OutstandingBookings } from "@/lib/types";

const BOOKINGS = "netgainz.net_gainz.operations.bookings";

/**
 * GET ?view=outstanding — every booking with a balance still owed, oldest first.
 * GET ?months=3         — bookings, hours and money per facility, weekday and hour.
 */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const sp = req.nextUrl.searchParams;
  const branch = branchParam(await currentBranch(), "&");

  if (sp.get("view") === "outstanding") {
    const { data, status } = await frappeRequest<{ message: OutstandingBookings }>(
      `api/method/${BOOKINGS}.outstanding_bookings${branch.replace(/^&/, "?")}`,
      { sessionCookie: session.frappeCookies }
    );
    return NextResponse.json(data?.message ?? data ?? null, { status });
  }

  const months = Number(sp.get("months")) || 3;
  const { data, status } = await frappeRequest<{ message: BookingReport }>(
    `api/method/${BOOKINGS}.get_booking_report?months=${months}${branch}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
