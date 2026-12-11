import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";

const PUSH = "netgainz.net_gainz.push";

/**
 * Reminders on the phone.
 *
 * GET ?what=key      the site's public key, needed to subscribe a device
 * GET ?what=devices  the devices this login has switched reminders on for
 * GET ?what=latest   the reminders waiting for this login — called by the
 *                    service worker when an (empty) push arrives
 * POST { action }    subscribe | unsubscribe | test
 */
const READS: Record<string, string> = {
  key: "get_public_key",
  devices: "my_devices",
  latest: "latest",
};

const ACTIONS: Record<string, string> = {
  subscribe: "save_subscription",
  unsubscribe: "remove_subscription",
  test: "send_test",
};

export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const method = READS[req.nextUrl.searchParams.get("what") ?? ""];
  if (!method) return NextResponse.json({ error: "Not found" }, { status: 404 });

  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/${PUSH}.${method}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, {
    status,
    // What is waiting changes by the minute; never serve it from a cache.
    headers: { "Cache-Control": "no-store" },
  });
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
  if (!method) return NextResponse.json({ error: "Unknown action" }, { status: 404 });

  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/${PUSH}.${method}`,
    { method: "POST", body: JSON.stringify(fields), sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
