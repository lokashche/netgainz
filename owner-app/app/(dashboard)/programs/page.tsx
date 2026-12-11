import { getSession } from "@/lib/session";
import { redirect } from "next/navigation";
import { buildHref, fetchListPage, readPageParams } from "@/lib/pagination";
import Pagination from "@/app/components/Pagination";
import type { Program } from "@/lib/types";

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

const STATUS_TABS: { label: string; value: string }[] = [
  { label: "All", value: "" },
  { label: "Active", value: "active" },
  { label: "Inactive", value: "inactive" },
];

function activeBadge(isActive: number): string {
  const base = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium";
  return isActive === 1
    ? `${base} bg-[rgba(52,211,153,0.15)] text-[#34D399]`
    : `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791]`;
}

export default async function ProgramsPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");

  const sp = await searchParams;
  const status = typeof sp.status === "string" ? sp.status : "";
  const q = typeof sp.q === "string" ? sp.q : "";

  const filters: string[][] = [];
  if (status === "active") filters.push(["is_active", "=", "1"]);
  if (status === "inactive") filters.push(["is_active", "=", "0"]);
  if (q) filters.push(["program_name", "like", `%${q}%`]);

  const requested = readPageParams(sp);
  const {
    rows: programs,
    total,
    page,
    pageSize,
  } = await fetchListPage<Program>({
    doctype: "Program",
    fields: ["name", "program_name", "description", "is_active"],
    filters,
    orderBy: "program_name asc",
    sessionCookie: session.frappeCookies,
    ...requested,
  });

  return (
    <div>
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-bold text-[#E6EDEA]">Programs</h1>
        <a
          href="/programs/new"
          className="inline-flex items-center px-4 py-2 bg-[#34D399] text-[#0B100E] text-sm font-semibold rounded-lg hover:bg-[#6EE7B7] transition-colors"
        >
          Add Program
        </a>
      </div>

      {/* Filters row */}
      <div className="flex flex-col sm:flex-row gap-4 mb-6">
        {/* Status tabs */}
        <div className="flex gap-1 bg-[#131A17] p-1 rounded-lg overflow-x-auto ng-noscrollbar">
          {STATUS_TABS.map((tab) => {
            const isActive = status === tab.value;
            // Changing the filter changes the result set, so drop the page number.
            const href = buildHref("/programs", sp, {
              status: tab.value || undefined,
              page: undefined,
            });
            return (
              <a
                key={tab.value}
                href={href}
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

        {/* Search */}
        <form method="GET" className="flex gap-2 flex-1 max-w-sm">
          {status && <input type="hidden" name="status" value={status} />}
          <input type="hidden" name="size" value={pageSize} />
          <input
            type="search"
            name="q"
            defaultValue={q}
            placeholder="Search by name…"
            className="flex-1 px-3 py-2 text-sm rounded-lg focus:outline-none focus:ring-2 bg-[#1A211E] border border-[#232D28] text-[#E6EDEA] placeholder:text-[#8A9791] focus:ring-[#34D399]"
          />
          <button
            type="submit"
            className="px-3 py-2 text-sm bg-[#1A211E] text-[#E6EDEA] border border-[#232D28] hover:bg-[#34D399] hover:text-[#0B100E] rounded-lg transition-colors"
          >
            Search
          </button>
        </form>
      </div>

      {/* Table */}
      <div className="bg-[#131A17] rounded-xl border border-[#232D28] overflow-hidden">
        {programs.length === 0 ? (
          <div className="text-center py-16 text-[#8A9791]">
            <p className="text-lg font-medium">No programs found</p>
            <p className="text-sm mt-1">Try adjusting your search or filters.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[#232D28]">
              <thead className="bg-[#1A211E]">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Program Name
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Description
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Active
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#232D28]">
                {programs.map((program) => (
                  <tr
                    key={program.name}
                    className="hover:bg-[#1A211E] transition-colors cursor-pointer"
                  >
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/programs/${program.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {program.program_name}
                      </a>
                    </td>
                    <td className="px-6 py-4 max-w-xs">
                      <a
                        href={`/programs/${program.name}`}
                        className="block w-full h-full text-sm text-[#8A9791] truncate"
                      >
                        {program.description ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a href={`/programs/${program.name}`} className="block w-full h-full">
                        <span className={activeBadge(program.is_active)}>
                          {program.is_active === 1 ? "Active" : "Inactive"}
                        </span>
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
            basePath="/programs"
            searchParams={sp}
            page={page}
            pageSize={pageSize}
            total={total}
            shown={programs.length}
            noun="programs"
          />
        )}
      </div>
    </div>
  );
}
