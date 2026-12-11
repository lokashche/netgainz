import { NextRequest, NextResponse } from "next/server";
import { decodeId, frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import type { Facility } from "@/lib/types";

type Params = { params: Promise<{ id: string }> };

/** One facility with its rate card (the list leaves the child rows out). */
export async function GET(_req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId } = await params;
  const id = decodeId(rawId);
  const { data, status } = await frappeRequest<{ data: Facility }>(
    `api/resource/Facility/${encodeURIComponent(id)}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data, { status });
}

export async function PUT(req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId } = await params;
  const id = decodeId(rawId);
  const body = await req.text();
  const { data, status } = await frappeRequest<{ data: Facility }>(
    `api/resource/Facility/${encodeURIComponent(id)}`,
    { method: "PUT", body, sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data, { status });
}

export async function DELETE(_req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: rawId } = await params;
  const id = decodeId(rawId);
  const { data, status } = await frappeRequest(
    `api/resource/Facility/${encodeURIComponent(id)}`,
    { method: "DELETE", sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data, { status });
}
