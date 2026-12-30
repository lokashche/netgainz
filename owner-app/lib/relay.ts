import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";

/** Pass one request to a backend method as the signed-in user, and its answer back. */
export async function relay(method: string, req?: NextRequest, query = "") {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Your session has expired. Sign in again." }, { status: 401 });
  }
  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/netgainz.net_gainz.operations.${method}${query}`,
    {
      sessionCookie: session.frappeCookies,
      ...(req ? { method: "POST", body: await req.text() } : {}),
    }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
