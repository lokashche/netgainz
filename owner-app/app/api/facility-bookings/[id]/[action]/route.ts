import { NextRequest, NextResponse } from "next/server";
import { decodeId, frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import type { BookingResult } from "@/lib/types";

const BOOKINGS = "netgainz.net_gainz.operations.bookings";

/** What may be done to a booking after it is taken, and the method behind each. */
const ACTIONS: Record<string, string> = {
  // Take the balance, or part of it.
  pay: "collect_payment",
  // Free the slot. The unpaid part is waived; a refund is the owner's call.
  cancel: "cancel_booking",
  // Move it to another day or time. No money changes.
  reschedule: "reschedule_booking",
};

type Params = { params: Promise<{ id: string; action: string }> };

export async function POST(req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId, action } = await params;
  const method = ACTIONS[action];
  if (!method) {
    return NextResponse.json({ error: "Unknown booking action" }, { status: 404 });
  }

  let payload: Record<string, unknown> = {};
  try {
    payload = (await req.json()) as Record<string, unknown>;
  } catch {
    payload = {};
  }

  const { data, status } = await frappeRequest<{ message: BookingResult }>(
    `api/method/${BOOKINGS}.${method}`,
    {
      method: "POST",
      body: JSON.stringify({ ...payload, booking: decodeId(rawId) }),
      sessionCookie: session.frappeCookies,
    }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
