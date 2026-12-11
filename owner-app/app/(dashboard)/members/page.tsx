import { getSession } from "@/lib/session";
import { branchFilters, currentBranch } from "@/lib/branchScope";
import { redirect } from "next/navigation";
import { buildHref, fetchListPage, readPageParams } from "@/lib/pagination";
import Pagination from "@/app/components/Pagination";
import type { Member, MemberStatus } from "@/lib/types";

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

const STATUS_TABS: { label: string; value: string }[] = [
  { label: "All", value: "" },
  { label: "Active", value: "Active" },
  { label: "Inactive", value: "Inactive" },
  { label: "Frozen", value: "Frozen" },
];

function statusBadge(status: MemberStatus): string {
  const base = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium";
  switch (status) {
    case "Active":
      return `${base} bg-[rgba(52,211,153,0.15)] text-[#34D399]`;
    case "Inactive":
      return `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791]`;
    case "Frozen":
      return `${base} bg-[rgba(110,231,183,0.15)] text-[#6EE7B7]`;
    default: {
      const _exhaustive: never = status;
      return `${base} bg-[rgba(138,151,145,0.15)] text-[#8A9791] /* ${_exhaustive} */`;
    }
  }
}

export default async function MembersPage({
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
  // Stage 10.3: follow the branch switcher.
  filters.push(...branchFilters(await currentBranch()));
  if (status) filters.push(["status", "=", status]);
  // A query with a digit in it is a member ID (KE1105, or just 1105); anything
  // else is a name. IDs always carry digits and people's names never do.
  if (q) {
    filters.push(
      /\d/.test(q) ? ["name", "like", `%${q}%`] : ["full_name", "like", `%${q}%`]
    );
  }

  const requested = readPageParams(sp);
  const {
    rows: members,
    total,
    page,
    pageSize,
  } = await fetchListPage<Member>({
    doctype: "Member",
    fields: ["name", "full_name", "phone", "email", "status"],
    filters,
    orderBy: "full_name asc",
    sessionCookie: session.frappeCookies,
    ...requested,
  });

  return (
    <div>
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 className="text-2xl font-bold text-[#E6EDEA]">Members</h1>
        <div className="flex items-center gap-3">
          <a
            href={buildHref("/api/members/export", {}, { status: status || undefined, q: q || undefined })}
            download
            className="inline-flex items-center px-4 py-2 text-sm font-medium rounded-lg border border-[#232D28] text-[#8A9791] hover:text-[#E6EDEA] hover:border-[#34D399] transition-colors"
          >
            Download CSV
          </a>
          <a
            href="/members/new"
            className="inline-flex items-center px-4 py-2 bg-[#34D399] text-[#0B100E] text-sm font-semibold rounded-lg hover:bg-[#6EE7B7] transition-colors"
          >
            Add Member
          </a>
        </div>
      </div>

      {/* Filters row */}
      <div className="flex flex-col sm:flex-row gap-4 mb-6">
        {/* Status tabs */}
        <div className="flex gap-1 bg-[#131A17] p-1 rounded-lg overflow-x-auto ng-noscrollbar">
          {STATUS_TABS.map((tab) => {
            const isActive = status === tab.value;
            // Changing the filter changes the result set, so drop the page number.
            const href = buildHref("/members", sp, {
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
            placeholder="Search by name or ID…"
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
        {members.length === 0 ? (
          <div className="text-center py-16 text-[#8A9791]">
            <p className="text-lg font-medium">No members found</p>
            <p className="text-sm mt-1">Try adjusting your search or filters.</p>
          </div>
        ) : (
          <>
          {/* Phone: one row per person, the whole row a tap target — no table
              to scroll sideways. The table below is for tablet and up. */}
          <ul className="md:hidden">
            {members.map((member) => (
              <li key={member.name} className="border-b border-[#E6EDEA]/[0.05] last:border-b-0">
                <a
                  href={`/members/${member.name}`}
                  className="flex items-center gap-3 px-4 py-3 min-h-[60px] active:bg-[#E6EDEA]/[0.05]"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] text-[#E6EDEA] truncate">
                      {member.full_name}
                    </span>
                    <span className="block text-xs text-[#8A9791] truncate">
                      <span className="font-mono">{member.name}</span>
                      {member.phone ? ` · ${member.phone}` : ""}
                    </span>
                  </span>
                  <span className={statusBadge(member.status)}>{member.status}</span>
                  <span className="text-[#5B6763]" aria-hidden="true">
                    ›
                  </span>
                </a>
              </li>
            ))}
          </ul>
          <div className="hidden md:block overflow-x-auto">
            <table className="min-w-full divide-y divide-[#232D28]">
              <thead className="bg-[#1A211E]">
                <tr>
                  <th className="hidden sm:table-cell px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Member ID
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Full Name
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Phone
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-[#8A9791] uppercase tracking-wider">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#232D28]">
                {members.map((member) => (
                  <tr
                    key={member.name}
                    className="hover:bg-[#1A211E] transition-colors cursor-pointer"
                  >
                    <td className="hidden sm:table-cell px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/members/${member.name}`}
                        className="block w-full h-full text-sm font-mono text-[#6EE7B7]"
                      >
                        {member.name}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/members/${member.name}`}
                        className="block w-full h-full text-sm text-[#E6EDEA]"
                      >
                        {member.full_name}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a
                        href={`/members/${member.name}`}
                        className="block w-full h-full text-sm text-[#8A9791]"
                      >
                        {member.phone ?? "—"}
                      </a>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <a href={`/members/${member.name}`} className="block w-full h-full">
                        <span className={statusBadge(member.status)}>{member.status}</span>
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        )}
        {total > 0 && (
          <Pagination
            basePath="/members"
            searchParams={sp}
            page={page}
            pageSize={pageSize}
            total={total}
            shown={members.length}
            noun="members"
          />
        )}
      </div>
    </div>
  );
}
