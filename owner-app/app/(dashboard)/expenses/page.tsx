import Link from "next/link";
import { frappeRequest, getGymSettings, getRole } from "@/lib/frappe";
import { PROPS_VERTICAL } from "@/lib/nav";
import { day, rs } from "@/lib/orders";
import { Empty, List, ListRow, Title } from "@/app/components/kit";
import { getSession } from "@/lib/session";
import { branchFilters, currentBranch } from "@/lib/branchScope";
import { redirect } from "next/navigation";
import { buildHref, fetchListPage, readPageParams } from "@/lib/pagination";
import Pagination from "@/app/components/Pagination";
import RepeatingExpensesBanner from "@/app/components/RepeatingExpensesBanner";
import ExpensesBooksBanner from "@/app/components/ExpensesBooksBanner";
import type { GymExpense, ExpenseCategory } from "@/lib/types";

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

// One row per is_recurring value, so the summary cards can cover every matching
// expense without pulling them all down.
type ExpenseSummaryRow = { is_recurring: 0 | 1; cnt: number; amt: number | null };

function formatDate(dateStr?: string): string {
  if (!dateStr) return "—";
  return new Date(dateStr).toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function formatAmount(amount?: number): string {
  if (amount === undefined || amount === null) return "—";
  return Number(amount).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export default async function ExpensesPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");

  const sp = await searchParams;
  const categoryFilter = typeof sp.category === "string" ? sp.category : "";
  const recurringFilter = typeof sp.recurring === "string" ? sp.recurring : "";

  const filters: string[][] = [];
  if (categoryFilter) filters.push(["category", "=", categoryFilter]);
  // Stage 10.3: follow the branch switcher.
  filters.push(...branchFilters(await currentBranch()));
  if (recurringFilter === "1") filters.push(["is_recurring", "=", "1"]);
  else if (recurringFilter === "0") filters.push(["is_recurring", "=", "0"]);

  // Roll the summary up in the database so the cards describe every matching
  // expense rather than only the page on screen.
  const summaryParams = new URLSearchParams();
  summaryParams.set(
    "fields",
    JSON.stringify(["is_recurring", "count(name) as cnt", "sum(amount) as amt"])
  );
  if (filters.length > 0) summaryParams.set("filters", JSON.stringify(filters));
  summaryParams.set("group_by", "is_recurring");
  summaryParams.set("limit_page_length", "0");

  const requested = readPageParams(sp);

  const [listResult, categoriesRes, summaryRes] = await Promise.all([
    fetchListPage<GymExpense>({
      doctype: "Expense",
      fields: ["name", "date", "category", "amount", "vendor", "is_recurring", "frequency"],
      filters,
      orderBy: "date desc",
      sessionCookie: session.frappeCookies,
      ...requested,
    }),
    frappeRequest<{ data: ExpenseCategory[] }>(
      `api/resource/Expense%20Category?fields=${encodeURIComponent(JSON.stringify(["name", "category_name"]))}&order_by=${encodeURIComponent("category_name asc")}&limit_page_length=0`,
      { sessionCookie: session.frappeCookies }
    ),
    frappeRequest<{ data: ExpenseSummaryRow[] }>(
      `api/resource/Expense?${summaryParams.toString()}`,
      { sessionCookie: session.frappeCookies }
    ),
  ]);

  const { rows: expenses, total, page, pageSize } = listResult;
  const categories: ExpenseCategory[] = categoriesRes.data?.data ?? [];

  // Summary stats, across all expenses matching the current filters
  const summary: ExpenseSummaryRow[] = summaryRes.data?.data ?? [];
  const totalAmount = summary.reduce((sum, r) => sum + (Number(r.amt) || 0), 0);
  const recurringCount =
    summary.find((r) => Number(r.is_recurring) === 1)?.cnt ?? 0;
  const oneTimeCount = summary.find((r) => Number(r.is_recurring) === 0)?.cnt ?? 0;

  const hasFilters = Boolean(categoryFilter || recurringFilter);

  // Changing the filter changes the result set, so drop the page number.
  function recurringTabHref(val: string): string {
    return buildHref("/expenses", sp, { recurring: val || undefined, page: undefined });
  }

  const { vertical } = await getGymSettings(session.frappeCookies);
  if (vertical === PROPS_VERTICAL) {
    const add = (await getRole(session.frappeCookies)) === "owner" && (
      <Link href="/expenses/new" className="ng-btn ng-btn-primary shrink-0">
        + Add expense
      </Link>
    );
    return (
      <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
        <Title action={total > 0 && add}>Expenses</Title>
        {total === 0 ? (
          <Empty title="No expenses yet" action={add}>
            Record rent, salaries, electricity and transport here. Record stock purchases in Purchases.
          </Empty>
        ) : (
          <>
            <div className="ng-card p-4 flex items-baseline justify-between gap-3">
              <span className="text-[15px] text-[#9CAAA4]">Total expenses</span>
              <span className="ng-fig text-[22px] text-[#E6EDEA]">{rs(totalAmount)}</span>
            </div>
            <List>
              {expenses.map((e) => (
                <ListRow
                  key={e.name}
                  href={`/expenses/${encodeURIComponent(e.name)}`}
                  mark={e.category ?? "Expense"}
                  title={e.category ?? "Expense"}
                  sub={[day(e.date ?? null), e.vendor].filter(Boolean).join(" · ")}
                  right={rs(Number(e.amount) || 0)}
                />
              ))}
            </List>
            {total > expenses.length && (
              <Pagination basePath="/expenses" searchParams={sp} page={page} pageSize={pageSize} total={total} shown={expenses.length} noun="expenses" />
            )}
          </>
        )}
      </div>
    );
  }

  // Build clear filters href
  const clearHref = "/expenses";

  return (
    <div>
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-bold text-[#E6EDEA]">Expenses</h1>
        <a
          href="/expenses/new"
          className="inline-flex items-center px-4 py-2 bg-[#34D399] text-[#0B100E] text-sm font-semibold rounded-lg hover:bg-[#6EE7B7] transition-colors"
        >
          Add Expense
        </a>
      </div>

      {/* Repeating expenses the app is behind on, raised as drafts */}
      <ExpensesBooksBanner />
      <RepeatingExpensesBanner />

      {/* Summary stat cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <div className="bg-[#131A17] border border-[#232D28] rounded-xl p-4">
          <p className="text-[#8A9791] text-xs uppercase tracking-wider mb-1">Total Expenses</p>
          <p className="text-[#E6EDEA] text-xl font-bold">
            ₹{formatAmount(totalAmount)}
          </p>
        </div>
        <div className="bg-[#131A17] border border-[#232D28] rounded-xl p-4">
          <p className="text-[#8A9791] text-xs uppercase tracking-wider mb-1">Recurring</p>
          <p className="text-[#E6EDEA] text-xl font-bold">{recurringCount}</p>
        </div>
        <div className="bg-[#131A17] border border-[#232D28] rounded-xl p-4">
          <p className="text-[#8A9791] text-xs uppercase tracking-wider mb-1">One-time</p>
          <p className="text-[#E6EDEA] text-xl font-bold">{oneTimeCount}</p>
        </div>
      </div>

      {/* Filter controls */}
      <div className="flex flex-col sm:flex-row gap-4 mb-6 items-start sm:items-center">
        {/* Recurring tabs */}
        <div className="flex gap-1 bg-[#131A17] p-1 rounded-lg overflow-x-auto ng-noscrollbar">
          {[
            { label: "All", value: "" },
            { label: "Recurring", value: "1" },
            { label: "One-time", value: "0" },
          ].map((tab) => {
            const isActive = recurringFilter === tab.value;
            return (
              <a
                key={tab.value}
                href={recurringTabHref(tab.value)}
                className={
                  isActive
                    ? "px-3 py-2.5 sm:py-1.5 text-sm font-semibold rounded-md whitespace-nowrap shrink-0 flex items-center bg-[#34D399] text-[#0B100E]"
                    : "px-3 py-2.5 sm:py-1.5 text-sm font-medium rounded-md whitespace-nowrap shrink-0 flex items-center text-[#8A9791] hover:text-[#E6EDEA]"
                }
              >
                {tab.label}
              </a>
            );
          })}
        </div>

        {/* Category filter form */}
        <form method="GET" className="flex gap-2 items-center">
          {recurringFilter && <input type="hidden" name="recurring" value={recurringFilter} />}
          <input type="hidden" name="size" value={pageSize} />
          <select
            name="category"
            defaultValue={categoryFilter}
            className="px-3 py-2 text-sm rounded-lg focus:outline-none focus:ring-2 bg-[#1A211E] border border-[#232D28] text-[#E6EDEA] focus:ring-[#34D399] appearance-none"
          >
            <option value="">All Categories</option>
            {categories.map((cat) => (
              <option key={cat.name} value={cat.name}>
                {cat.category_name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="px-3 py-2 text-sm bg-[#1A211E] text-[#E6EDEA] border border-[#232D28] hover:bg-[#34D399] hover:text-[#0B100E] rounded-lg transition-colors"
          >
            Filter
          </button>
        </form>

        {/* Clear filters */}
        {hasFilters && (
          <a
            href={clearHref}
            className="text-[#8A9791] hover:text-[#34D399] text-sm transition-colors"
          >
            Clear filters
          </a>
        )}
      </div>

      {/* Table */}
      <div className="bg-[#131A17] rounded-xl border border-[#232D28] overflow-hidden">
        {expenses.length === 0 ? (
          <div className="text-center py-16 text-[#8A9791]">
            <p className="text-lg font-medium">No expenses found</p>
            <p className="text-sm mt-1">Try adjusting your filters or add a new expense.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[#232D28]">
              <thead className="bg-[#1A211E]">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Date
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Category
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Vendor
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Amount
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Type
                  </th>
                  <th className="hidden sm:table-cell px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Frequency
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#232D28]">
                {expenses.map((exp) => (
                  <tr
                    key={exp.name}
                    className="border-b border-[#232D28] hover:bg-[#1A211E] transition-colors cursor-pointer"
                  >
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/expenses/${exp.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {formatDate(exp.date)}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/expenses/${exp.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {exp.category ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/expenses/${exp.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {exp.vendor ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right">
                      <a
                        href={`/expenses/${exp.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        ₹{formatAmount(exp.amount)}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a href={`/expenses/${exp.name}`} className="block w-full h-full">
                        {exp.is_recurring === 1 ? (
                          <span className="bg-[rgba(110,231,183,0.15)] text-[#6EE7B7] text-xs font-medium px-2.5 py-0.5 rounded-full">
                            Recurring
                          </span>
                        ) : (
                          <span className="bg-[rgba(138,151,145,0.15)] text-[#8A9791] text-xs font-medium px-2.5 py-0.5 rounded-full">
                            One-time
                          </span>
                        )}
                      </a>
                    </td>
                    <td className="hidden sm:table-cell px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/expenses/${exp.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {exp.is_recurring === 1 ? (exp.frequency ?? "—") : "—"}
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
            basePath="/expenses"
            searchParams={sp}
            page={page}
            pageSize={pageSize}
            total={total}
            shown={expenses.length}
            noun="expenses"
          />
        )}
      </div>
    </div>
  );
}
