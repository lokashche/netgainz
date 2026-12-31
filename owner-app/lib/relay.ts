import { NextRequest, NextResponse } from "next/server";
import { extractFrappeError, frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";

const EXPIRED = "Your session has expired. Sign in again.";
const BASE = "api/method/netgainz.net_gainz.";

/** Pass one request to a backend method as the signed-in user, and its answer back. */
export async function relay(method: string, req?: NextRequest, query = "") {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: EXPIRED }, { status: 401 });
  }
  const { data, status } = await frappeRequest<{ message: unknown }>(
    `${BASE}operations.${method}${query}`,
    {
      sessionCookie: session.frappeCookies,
      ...(req ? { method: "POST", body: await req.text() } : {}),
    }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}

/** Pass a file the backend makes straight through, or the sentence that says why not. */
export async function relayFile(method: string, query: string, failed: string) {
  const session = await getSession();
  if (!session.frappeCookies) return NextResponse.json({ error: EXPIRED }, { status: 401 });
  const res = await fetch(`${process.env.FRAPPE_URL}/${BASE}${method}${query}`, {
    headers: { Cookie: session.frappeCookies },
    cache: "no-store",
  });
  const disposition = res.headers.get("content-disposition");
  if (!res.ok || !disposition) {
    const error = extractFrappeError(await res.json().catch(() => ({})));
    return NextResponse.json({ error: error ?? failed }, { status: res.ok ? 502 : res.status });
  }
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": disposition,
      "Cache-Control": "no-store",
    },
  });
}
