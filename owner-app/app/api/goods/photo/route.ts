import { NextRequest, NextResponse } from "next/server";
import { relay } from "@/lib/relay";
import { getSession } from "@/lib/session";

/** An item's photo. Its address changes with the photo, so this phone may keep it. */
export async function GET(req: NextRequest) {
  const session = await getSession();
  if (!session.frappeCookies) return new NextResponse(null, { status: 401 });
  const name = req.nextUrl.searchParams.get("name") ?? "";
  const res = await fetch(
    `${process.env.FRAPPE_URL}/api/method/netgainz.net_gainz.operations.goods.photo?goods_item=${encodeURIComponent(name)}`,
    { headers: { Cookie: session.frappeCookies }, cache: "no-store" }
  );
  if (!res.ok || !res.headers.get("content-type")?.startsWith("image/jpeg")) return new NextResponse(null, { status: 404 });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": "image/jpeg",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "private, max-age=2592000, immutable",
    },
  });
}

/** Set it, or take it off. */
export async function POST(req: NextRequest) {
  return relay("goods.set_photo", req);
}
