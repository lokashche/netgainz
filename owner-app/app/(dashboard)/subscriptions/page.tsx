import { getSession } from "@/lib/session";
import { branchFilters, currentBranch } from "@/lib/branchScope";
import Link from "next/link";
import { redirect } from "next/navigation";
import { frappeRequest } from "@/lib/frappe";
import { buildHref, fetchListPage, readPageParams } from "@/lib/pagination";
import Pagination from "@/app/components/Pagination";
import type { Subscription, SubscriptionStatus } from "@/lib/types";

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

type UnbillableRow = {
  membership: string;
  member_name: string;
  membership_plan?: string;
  reason: string;
};

/**
 * Memberships with no resolvable price — enrolled, but not being billed.
 *
 * A price lives on the membership (blank falls back to the plan). When neither
 * has one, no Subscription is provisioned at all: better an obvious gap here than
 * a submitted Rs.0 invoice, which is silent revenue leakage. This is the owner's
 * worklist before switching billing on.
 */
async function fetchUnbillable(sessionCookie: string): Promise<UnbillableRow[]> {
  const { data } = await frappeRequest<{ message: { rows: UnbillableRow[] } }>(
    "api/method/netgainz.net_gainz.accounting.billing.unbillable_memberships",
    { sessionCookie }
  );
  return data?.message?.rows ?? [];
}

const STATUS_TABS: { label: string; value: string }[] = [
  { label: "All", value: "" },
  { label: "Trial", value: "Trial" },
  { label: "Pending", value: "Pending" },
  { label: "Paid", value: "Paid" },
  { label: "Overdue", value: "Overdue" },
  { label: "Partial", value: "Partial" },
  { label: "Written Off", value: "Written Off" },
];

function statusBadge(status: SubscriptionStatus): string {
  const base = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium";
  switch (status) {
    case "Paid":
      return `${base} bg-[rgba(52,211,153,0.15)] text-[#34D399]`;
    case "Trial":
      // On a free trial: training, not yet billed.
      return `${base} bg-[rgba(110,231,183,0.15)] text-[#6EE7B7]`;
    case "Pending":
      return `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791]`;
    case "Overdue":
      return `${base} bg-[rgba(248,113,113,0.15)] text-[#F87171]`;
    case "Partial":
      return `${base} bg-[rgba(110,231,183,0.15)] text-[#6EE7B7]`;
    case "Written Off":
      // WP-8: settled as uncollectable, not collected.
      return `${base} bg-[rgba(251,191,36,0.15)] text-[#FBBF24]`;
    case "Cancelled":
      // OP-3: terminal — billing stopped.
      return `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791]`;
    default: {
      const _exhaustive: never = status;
      return `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791] /* ${_exhaustive} */`;
    }
  }
}

function tabClass(isActive: boolean, value: string): string {
  const base = "px-3 py-2.5 sm:py-1.5 text-sm font-medium rounded-md whitespace-nowrap shrink-0 flex items-center transition-colors";
  if (!isActive) return `${base} text-[#8A9791] hover:text-[#E6EDEA]`;
  switch (value) {
    case "Paid":
      return `${base} bg-[rgba(52,211,153,0.15)] text-[#34D399] font-semibold`;
    case "Overdue":
      return `${base} bg-[rgba(248,113,113,0.15)] text-[#F87171] font-semibold`;
    case "Partial":
      return `${base} bg-[rgba(110,231,183,0.15)] text-[#6EE7B7] font-semibold`;
    case "Written Off":
      return `${base} bg-[rgba(251,191,36,0.15)] text-[#FBBF24] font-semibold`;
    default:
      return `${base} bg-[#34D399] text-[#0B100E] font-semibold`;
  }
}

function formatCurrency(value?: number): string {
  if (value === undefined || value === null) return "—";
  return Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default async function SubscriptionsPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");

  const sp = await searchParams;
  const statusFilter = typeof sp.status === "string" ? sp.status : "";
  const memberFilter = typeof sp.member === "string" ? sp.member : "";

  const filters: string[][] = [];
  if (statusFilter) filters.push(["status", "=", statusFilter]);
  if (memberFilter) filters.push(["member", "=", memberFilter]);
  // Stage 10.3: follow the branch switcher — except on one member's own list.
  if (!memberFilter) filters.push(...branchFilters(await currentBranch()));

  const requested = readPageParams(sp);
  const {
    rows: subscriptions,
    total,
    page,
    pageSize,
  } = await fetchListPage<Subscription>({
    doctype: "Membership",
    fields: [
      "name",
      "member",
      "member_name",
      "membership_plan",
      "month",
      "tariff",
      "fee_collected",
      "balance_due",
      "status",
      "due_date",
    ],
    filters,
    orderBy: "due_date desc",
    sessionCookie: session.frappeCookies,
    ...requested,
  });

  const unbillable = await fetchUnbillable(session.frappeCookies);

  return (
    <div>
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-bold text-[#E6EDEA]">Subscriptions</h1>
        <Link
          href="/subscriptions/new"
          className="inline-flex items-center px-4 py-2 bg-[#34D399] text-[#0B100E] text-sm font-semibold rounded-lg hover:bg-[#6EE7B7] transition-colors"
        >
          Add Subscription
        </Link>
      </div>

      {/* Not being billed — the pre-go-live worklist */}
      {unbillable.length > 0 && (
        <div className="rounded-lg bg-[rgba(251,191,36,0.08)] border border-[#FBBF24] px-4 py-3 mb-6 text-sm text-[#FBBF24]">
          <p className="font-semibold">
            {unbillable.length} membership{unbillable.length === 1 ? " is" : "s are"} not
            being billed — no price on the membership or the plan.
          </p>
          <ul className="mt-2 space-y-1">
            {unbillable.slice(0, 8).map((row) => (
              <li key={row.membership}>
                <a
                  href={`/subscriptions/${encodeURIComponent(row.membership)}`}
                  className="underline hover:text-[#E6EDEA]"
                >
                  {row.member_name}
                </a>
                {row.membership_plan ? ` — ${row.membership_plan}` : ""}
              </li>
            ))}
          </ul>
          {unbillable.length > 8 && (
            <p className="mt-2 text-xs">…and {unbillable.length - 8} more.</p>
          )}
        </div>
      )}

      {/* Status filter tabs */}
      <div className="flex gap-1 bg-[#131A17] p-1 rounded-lg mb-6 flex-wrap">
        {STATUS_TABS.map((tab) => {
          const isActive = statusFilter === tab.value;
          // Changing the filter changes the result set, so drop the page number.
          const href = buildHref("/subscriptions", sp, {
            status: tab.value || undefined,
            page: undefined,
          });
          return (
            <a
              key={tab.value}
              href={href}
              className={tabClass(isActive, tab.value)}
            >
              {tab.label}
            </a>
          );
        })}
      </div>

      {/* Table */}
      <div className="bg-[#131A17] rounded-xl border border-[#232D28] overflow-hidden">
        {subscriptions.length === 0 ? (
          <div className="text-center py-16 text-[#8A9791]">
            <p className="text-lg font-medium">No subscriptions found</p>
            <p className="text-sm mt-1">Try adjusting your filters or add a new subscription.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[#232D28]">
              <thead className="bg-[#1A211E]">
                <tr>
                  <th className="hidden sm:table-cell px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Sub ID
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Member Name
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Plan
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Month
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Tariff
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Collected
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Balance Due
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Status
                  </th>
                  <th className="hidden sm:table-cell px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Due Date
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#232D28]">
                {subscriptions.map((sub) => (
                  <tr
                    key={sub.name}
                    className="border-b border-[#232D28] hover:bg-[#1A211E] transition-colors cursor-pointer"
                  >
                    <td className="hidden sm:table-cell px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full font-mono text-[#6EE7B7] text-sm"
                      >
                        {sub.name}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {sub.member_name ?? sub.member}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {sub.membership_plan ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {sub.month ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {formatCurrency(sub.tariff)}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {formatCurrency(sub.fee_collected)}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm font-medium"
                      >
                        <span className={Number(sub.balance_due) > 0 ? "text-[#F87171]" : "text-[#34D399]"}>
                          {formatCurrency(sub.balance_due)}
                        </span>
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a href={`/subscriptions/${sub.name}`} className="block w-full h-full">
                        <span className={statusBadge(sub.status)}>{sub.status}</span>
                      </a>
                    </td>
                    <td className="hidden sm:table-cell px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/subscriptions/${sub.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {sub.due_date ?? "—"}
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {total > 0 && (
          <Pagination
            basePath="/subscriptions"
            searchParams={sp}
            page={page}
            pageSize={pageSize}
            total={total}
            shown={subscriptions.length}
            noun="subscriptions"
          />
        )}
      </div>
    </div>
  );
}
