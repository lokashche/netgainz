import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchFilters, currentBranch } from "@/lib/branchScope";
import type { Facility } from "@/lib/types";

/**
 * The spaces a business rents by the slot — turfs, courts, a studio room.
 * Plain records, so this goes through Frappe's resource API like plans do;
 * the booking and money rules live behind /api/facility-bookings.
 */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const activeOnly = req.nextUrl.searchParams.get("active_only") === "1";
  const fields = JSON.stringify([
    "name",
    "facility_name",
    "branch",
    "kind",
    "is_active",
    "rate_per_hour",
    "slot_minutes",
    "opens_at",
    "closes_at",
  ]);
  const filters: Array<Array<string | number>> = [...branchFilters(await currentBranch())];
  if (activeOnly) filters.push(["is_active", "=", 1]);

  let path = `api/resource/Facility?fields=${encodeURIComponent(fields)}&limit=100&order_by=${encodeURIComponent("facility_name asc")}`;
  if (filters.length > 0) {
    path += `&filters=${encodeURIComponent(JSON.stringify(filters))}`;
  }

  const { data, status } = await frappeRequest<{ data: Facility[] }>(path, {
    sessionCookie: session.frappeCookies,
  });
  return NextResponse.json(data, { status });
}

export async function POST(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const body = await req.text();
  const { data, status } = await frappeRequest<{ data: Facility }>("api/resource/Facility", {
    method: "POST",
    body,
    sessionCookie: session.frappeCookies,
  });
  return NextResponse.json(data, { status });
}
