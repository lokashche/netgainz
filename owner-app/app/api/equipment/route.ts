import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchParam, currentBranch } from "@/lib/branchScope";

const EQUIPMENT = "netgainz.net_gainz.operations.equipment";

/**
 * Equipment — what the business owns and keeps for years.
 *
 * GET              every item, with what it is worth now and what needs attention
 * GET ?item=NAME   one item with its history (purchase, services, repairs)
 * POST             { action, ...fields }:
 *                    save     add or change an item (optionally recording the purchase)
 *                    service  log a service or a repair
 *                    status   under repair / back in use / retired / sold
 */
const ACTIONS: Record<string, string> = {
  save: "save_equipment",
  service: "log_service",
  status: "set_status",
};

export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const sp = req.nextUrl.searchParams;
  const item = sp.get("item");
  const path = item
    ? `api/method/${EQUIPMENT}.equipment_detail?equipment=${encodeURIComponent(item)}`
    : `api/method/${EQUIPMENT}.list_equipment?include_retired=${sp.get("all") === "1" ? 1 : 0}${branchParam(
        await currentBranch(),
        "&"
      )}`;

  const { data, status } = await frappeRequest<{ message: unknown }>(path, {
    sessionCookie: session.frappeCookies,
  });
  return NextResponse.json(data?.message ?? data ?? null, { status });
}

export async function POST(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  let payload: Record<string, unknown> = {};
  try {
    payload = (await req.json()) as Record<string, unknown>;
  } catch {
    payload = {};
  }
  const { action, ...fields } = payload;
  const method = typeof action === "string" ? ACTIONS[action] : undefined;
  if (!method) return NextResponse.json({ error: "Unknown equipment action" }, { status: 404 });

  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/${EQUIPMENT}.${method}`,
    { method: "POST", body: JSON.stringify(fields), sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
