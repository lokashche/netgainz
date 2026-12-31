"use client";

// Reports — the GST and the accounts, one tap each.

import { List, ListRow, Problem, Title } from "@/app/components/kit";
import { NOT_ALLOWED } from "@/lib/frappe";
import { REPORTS } from "@/lib/reports";
import { useRole } from "@/lib/role";

const chevron = <span className="text-[#9CAAA4]">›</span>;

export default function PropsReports() {
  const { books } = useRole();
  if (!books) return <Problem>{NOT_ALLOWED}</Problem>;
  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title>Reports</Title>
      <h2 className="px-1 text-[17px] font-medium text-[#E6EDEA]">For the GST return</h2>
      <List>
        <ListRow href="/reports/gst" title="GST for a month" sub="Sales, purchases and HSN summary" right={chevron} />
      </List>
      <h2 className="px-1 pt-2 text-[17px] font-medium text-[#E6EDEA]">Accounts</h2>
      <List>
        {REPORTS.map((r) => (
          <ListRow key={r.key} href={`/reports/${r.key}`} title={r.label} sub={r.what} right={chevron} />
        ))}
        <ListRow href="/reports/pack" title="Accountant pack" sub="The main reports in one Excel file" right={chevron} />
      </List>
    </div>
  );
}
