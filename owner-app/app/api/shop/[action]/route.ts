import { NextRequest, NextResponse } from "next/server";
import { frappeRequest } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchParam, currentBranch } from "@/lib/branchScope";

const SHOP = "netgainz.net_gainz.operations.shop";

/**
 * The Shop — drinks, snacks, supplements.
 *
 * Reads (GET), each following the branch switcher:
 *   /api/shop/products   every product with what is on the shelf
 *   /api/shop/today      today's sales
 *   /api/shop/count      what the log says should be there, ready to count
 *   /api/shop/report     sales, cost and margin (?months=)
 *
 * Actions (POST) — the invoice, payment and stock all post on the server:
 *   /api/shop/products   add or change a product (owner)
 *   /api/shop/sell       a counter sale
 *   /api/shop/stock-in   stock bought
 *   /api/shop/count      record a count and the money collected
 */
const READS: Record<string, string> = {
  products: "list_products",
  today: "shop_today",
  count: "count_sheet",
  report: "shop_report",
};

const ACTIONS: Record<string, string> = {
  products: "save_product",
  sell: "sell",
  "stock-in": "stock_in",
  count: "record_count",
};

type Params = { params: Promise<{ action: string }> };

export async function GET(req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { action } = await params;
  const method = READS[action];
  if (!method) return NextResponse.json({ error: "Not found" }, { status: 404 });

  const sp = req.nextUrl.searchParams;
  const query = [
    action === "products" && sp.get("all") === "1" ? "include_inactive=1" : "",
    action === "report" ? `months=${Number(sp.get("months")) || 1}` : "",
    branchParam(await currentBranch(), "&").replace(/^&/, ""),
  ]
    .filter(Boolean)
    .join("&");

  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/${SHOP}.${method}${query ? `?${query}` : ""}`,
    { sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}

export async function POST(req: NextRequest, { params }: Params) {
  const session = await getSession();
  if (!session.frappeCookies) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { action } = await params;
  const method = ACTIONS[action];
  if (!method) return NextResponse.json({ error: "Not found" }, { status: 404 });

  const body = await req.text();
  const { data, status } = await frappeRequest<{ message: unknown }>(
    `api/method/${SHOP}.${method}`,
    { method: "POST", body, sessionCookie: session.frappeCookies }
  );
  return NextResponse.json(data?.message ?? data ?? null, { status });
}
