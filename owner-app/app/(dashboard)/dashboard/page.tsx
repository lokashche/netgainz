import { frappeRequest, getGymSettings, getRole } from "@/lib/frappe";
import { getSession } from "@/lib/session";
import { branchFilters, branchParam, currentBranch } from "@/lib/branchScope";
import { redirect } from "next/navigation";
import Link from "next/link";
import NavIcon from "@/app/components/NavIcon";
import DeviceSetup from "@/app/components/DeviceSetup";
import { modules, PROPS_VERTICAL } from "@/lib/nav";
import type {
  AssessmentsDue,
  BookingChannels,
  BookingDayView,
  ChurnRisk,
  DiscountsThisMonth,
  FollowupsDue,
  GymExpense,
  IncomeForPeriod,
  Member,
  OutstandingBookings,
  RenewalsDue,
  SetupStatus,
  Subscription,
  SubscriptionStatus,
} from "@/lib/types";

// ── helpers ─────────────────────────────────────────────────────────────────

function fmt(value: number): string {
  return value.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

/** Whole rupees read cleaner at headline size; paise show only when there are any. */
function money(value: number): string {
  const whole = Math.abs(value % 1) < 0.005;
  return value.toLocaleString("en-IN", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  });
}

/** Headline figures: whole rupees. The paise are on the screen behind each one. */
function rupees(value: number): string {
  return Math.round(value).toLocaleString("en-IN");
}

function formatShortDate(dateStr?: string): string {
  if (!dateStr) return "—";
  const d = new Date(dateStr);
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function clock(time?: string): string {
  if (!time) return "";
  const [h, m] = time.split(":").map(Number);
  const hour = ((h + 11) % 12) + 1;
  return `${hour}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "am" : "pm"}`;
}

function statusTag(status: SubscriptionStatus): string {
  switch (status) {
    case "Paid":
    case "Trial":
    case "Partial":
      return "ng-tag ng-tag-on";
    case "Overdue":
      return "ng-tag ng-tag-danger";
    case "Written Off":
      // WP-8: settled as uncollectable, not collected.
      return "ng-tag ng-tag-warn";
    case "Pending":
    case "Cancelled":
      return "ng-tag";
    default: {
      const _exhaustive: never = status;
      return `ng-tag /* ${_exhaustive} */`;
    }
  }
}

type UpNext = {
  key: string;
  href: string;
  /** The screen whose icon this row carries. */
  icon: string;
  /** A row about money owed now gets the lit chip. */
  on: boolean;
  title: string;
  sub: string;
  amount?: number;
  cta: string;
};

// ── page ────────────────────────────────────────────────────────────────────

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

export default async function DashboardPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");
  const cookie = session.frappeCookies;

  // Stage 12.1: a brand-new site has no business yet — every figure below would fail.
  const setup = await frappeRequest<{ message: SetupStatus }>(
    "api/method/netgainz.net_gainz.onboarding.get_setup_status",
    { sessionCookie: cookie }
  );
  if (setup.data?.message && !setup.data.message.company) redirect("/setup");

  // Stage 10.3: the branch chosen in the switcher ("" = all). Every figure below
  // follows it — method calls get ?branch=, record lists a branch filter.
  const branch = await currentBranch();
  const bq = branchParam(branch);
  const bf = branchFilters(branch);

  const settings = await getGymSettings(cookie);

  // A props business has its own home; this home is about members and slots.
  if (settings.vertical === PROPS_VERTICAL) redirect((await getRole(cookie)) === "purchases" ? "/purchases" : "/home");

  const isCashBasis = settings.accounting_method === "Cash";
  // Which of the three jobs this business has switched on. The home screen only
  // talks about the ones in use: a turf that sells no memberships is not shown
  // renewals, follow-ups or a list of subscriptions.
  const on = modules({
    vertical: settings.vertical,
    bookingsEnabled: !!settings.facility_bookings_enabled,
    shopEnabled: !!settings.shop_enabled,
    membershipsEnabled: !!settings.memberships_enabled,
  });
  const isTurf = on.isTurf;
  const bookingsOn = on.bookings;
  const membershipsOn = on.memberships;

  // Period helpers — default to the current calendar month; ?month=<offset> shifts it
  // back (0 = this month, -1 = last month, …), so a backfilled month like July can be
  // viewed. Matches the offset convention used by the Discounts page.
  const sp = await searchParams;
  const monthOffset = Number(typeof sp.month === "string" ? sp.month : 0) || 0;
  const now = new Date();
  const target = new Date(now.getFullYear(), now.getMonth() + monthOffset, 1);
  const currentMonthName = target.toLocaleString("en-US", { month: "long" }); // e.g. "July"
  const year = target.getFullYear();
  const monthIdx = target.getMonth(); // 0-indexed

  // The six months ending with the one being shown: the "In and out" chart and
  // the small trend bars on each figure. The last entry IS the month shown.
  const months = Array.from({ length: 6 }, (_, i) => {
    const d = new Date(year, monthIdx - (5 - i), 1);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const last = new Date(y, d.getMonth() + 1, 0).getDate();
    return {
      key: `${y}-${m}`,
      label: d.toLocaleString("en-US", { month: "short" }),
      start: `${y}-${m}-01`,
      end: `${y}-${m}-${String(last).padStart(2, "0")}`,
    };
  });
  const monthStart = months[5].start;
  const monthEnd = months[5].end;

  // DS-6: what has been given away in discounts in the month being shown. Owner-only
  // on the backend, so a staff session simply gets nothing back and the line is not shown.
  const discountsRes = await frappeRequest<{ message: DiscountsThisMonth }>(
    `api/method/netgainz.net_gainz.accounting.discount_report.discounts_this_month?start=${monthStart}&end=${monthEnd}${bq}`,
    { sessionCookie: cookie }
  );
  const discountsGiven = discountsRes.data?.message;

  // ── Build query paths ────────────────────────────────────────────────────

  // 1. Active members
  const membersPath = `api/resource/Member?fields=${encodeURIComponent(
    JSON.stringify(["name"])
  )}&filters=${encodeURIComponent(
    JSON.stringify([["status", "=", "Active"], ...bf])
  )}&limit=500`;

  // 2. Income, month by month — read from the books (Payment Entries / Sales Invoices)
  //    by the backend, never summed here from Membership.fee_collected / tariff: those
  //    are deprecated fields nothing writes, so real payments used to show as ₹0.
  //    - Cash basis: money received in the month (the same figure Profit First uses)
  //    - Accrual basis: fees billed in the month
  const incomePath = (start: string, end: string) =>
    `api/method/netgainz.net_gainz.accounting.income_report.get_income?start=${start}&end=${end}${bq}`;

  // 3. Expenses across the six months. docstatus < 2 keeps drafts and submitted
  //    expenses and drops cancelled ones — the same rule Profit First reads by, so
  //    an expense that was cancelled and re-entered is not counted twice.
  const expensesPath = `api/resource/Expense?fields=${encodeURIComponent(
    JSON.stringify(["name", "amount", "date"])
  )}&filters=${encodeURIComponent(
    JSON.stringify([
      ["date", "between", [months[0].start, monthEnd]],
      ["docstatus", "<", 2],
      ...bf,
    ])
  )}&limit=5000`;

  // 4. Overdue subscriptions
  const overdueSubsPath = `api/resource/Membership?fields=${encodeURIComponent(
    JSON.stringify(["name", "member_name", "balance_due", "month", "membership_plan"])
  )}&filters=${encodeURIComponent(
    JSON.stringify([["status", "=", "Overdue"], ...bf])
  )}&order_by=${encodeURIComponent("due_date asc")}&limit=500`;

  // 5. Partial subscriptions
  const partialSubsPath = `api/resource/Membership?fields=${encodeURIComponent(
    JSON.stringify(["name", "member_name", "balance_due", "month", "membership_plan"])
  )}&filters=${encodeURIComponent(
    JSON.stringify([["status", "=", "Partial"], ...bf])
  )}&order_by=${encodeURIComponent("due_date asc")}&limit=500`;

  // 6. Recent subscriptions (last 5)
  const recentSubsPath = `api/resource/Membership?fields=${encodeURIComponent(
    JSON.stringify([
      "name",
      "member_name",
      "membership_plan",
      "month",
      "balance_due",
      "status",
    ])
  )}&filters=${encodeURIComponent(JSON.stringify(bf))}&order_by=${encodeURIComponent("creation desc")}&limit=5`;

  // 7. Recent expenses (last 5)
  const recentExpensesPath = `api/resource/Expense?fields=${encodeURIComponent(
    JSON.stringify(["name", "date", "category", "amount", "vendor"])
  )}&filters=${encodeURIComponent(JSON.stringify(bf))}&order_by=${encodeURIComponent("date desc")}&limit=5`;

  // ── Parallel fetch ────────────────────────────────────────────────────────

  type OwedSub = Pick<
    Subscription,
    "name" | "member_name" | "balance_due" | "month" | "membership_plan"
  >;

  const [
    membersRes,
    incomeSeries,
    expensesRes,
    overdueSubsRes,
    partialSubsRes,
    recentSubsRes,
    recentExpensesRes,
    renewalsRes,
    churnRes,
    followupsRes,
    assessmentsRes,
    dayViewRes,
    owedBookingsRes,
    channelsRes,
  ] = await Promise.all([
    membershipsOn
      ? frappeRequest<{ data: Pick<Member, "name">[] }>(membersPath, { sessionCookie: cookie })
      : Promise.resolve(null),
    Promise.all(
      months.map((m) =>
        frappeRequest<{ message: IncomeForPeriod }>(incomePath(m.start, m.end), {
          sessionCookie: cookie,
        })
      )
    ),
    frappeRequest<{ data: Pick<GymExpense, "name" | "amount" | "date">[] }>(expensesPath, {
      sessionCookie: cookie,
    }),
    membershipsOn
      ? frappeRequest<{ data: OwedSub[] }>(overdueSubsPath, { sessionCookie: cookie })
      : Promise.resolve(null),
    membershipsOn
      ? frappeRequest<{ data: OwedSub[] }>(partialSubsPath, { sessionCookie: cookie })
      : Promise.resolve(null),
    membershipsOn
      ? frappeRequest<{
          data: Pick<
            Subscription,
            "name" | "member_name" | "membership_plan" | "month" | "balance_due" | "status"
          >[];
        }>(recentSubsPath, { sessionCookie: cookie })
      : Promise.resolve(null),
    frappeRequest<{
      data: Pick<GymExpense, "name" | "date" | "category" | "amount" | "vendor">[];
    }>(recentExpensesPath, { sessionCookie: cookie }),
    membershipsOn
      ? frappeRequest<{ message: RenewalsDue }>(
          `api/method/netgainz.net_gainz.operations.renewals.get_renewals_due${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        )
      : Promise.resolve(null),
    // Churn and re-assessment are gym questions; a turf has no check-in desk.
    isTurf
      ? Promise.resolve(null)
      : frappeRequest<{ message: ChurnRisk }>(
          `api/method/netgainz.net_gainz.operations.checkin.get_churn_risk${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        ),
    membershipsOn
      ? frappeRequest<{ message: FollowupsDue }>(
          `api/method/netgainz.net_gainz.operations.enquiries.get_followups_due${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        )
      : Promise.resolve(null),
    isTurf
      ? Promise.resolve(null)
      : frappeRequest<{ message: AssessmentsDue }>(
          `api/method/netgainz.net_gainz.operations.assessments.get_assessments_due${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        ),
    // Slot bookings: today's sheet, and every balance still owed on a booking.
    bookingsOn
      ? frappeRequest<{ message: BookingDayView }>(
          `api/method/netgainz.net_gainz.operations.bookings.day_view${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        )
      : Promise.resolve(null),
    bookingsOn
      ? frappeRequest<{ message: OutstandingBookings }>(
          `api/method/netgainz.net_gainz.operations.bookings.outstanding_bookings${branchParam(branch, "?")}`,
          { sessionCookie: cookie }
        )
      : Promise.resolve(null),
    // Money customers paid through a booking app that has not reached the bank yet.
    bookingsOn
      ? frappeRequest<{ message: BookingChannels }>(
          "api/method/netgainz.net_gainz.operations.channels.list_channels",
          { sessionCookie: cookie }
        )
      : Promise.resolve(null),
  ]);

  // ── Extract arrays ────────────────────────────────────────────────────────

  const members = membersRes?.data?.data ?? [];
  const expensesList = expensesRes.data?.data ?? [];
  const overdue = overdueSubsRes?.data?.data ?? [];
  const partial = partialSubsRes?.data?.data ?? [];
  const recentSubs = recentSubsRes?.data?.data ?? [];
  const recentExpenses = recentExpensesRes.data?.data ?? [];

  const renewals = renewalsRes?.data?.message;
  const renewalsDueSoon = renewals?.due_soon ?? [];
  const renewalsOverdue = renewals?.overdue ?? [];

  // OP-1: active members drifting away — the earliest churn signal there is.
  const churn = churnRes?.data?.message;
  const churnAbsent = churn?.absent ?? [];
  const churnThreshold = churn?.threshold_days ?? 14;

  // OP-5: re-assessments the gym has let slip. Deliberately overdue-only — at a
  // 90-day cadence a "due soon" card would be permanently lit and become wallpaper.
  const assessmentsOverdue = assessmentsRes?.data?.message?.overdue ?? [];

  // OP-2: enquiry follow-ups whose date has arrived — today's selling work.
  const followups = followupsRes?.data?.message;
  const followupsDue = [...(followups?.overdue ?? []), ...(followups?.due_today ?? [])];

  const dayView = dayViewRes?.data?.message;
  const owedBookings = owedBookingsRes?.data?.message;
  const heldByApps = Number(channelsRes?.data?.message?.held_total) || 0;
  const appsSetUp = (channelsRes?.data?.message?.channels ?? []).length > 0;
  // A business that takes bookings but has nothing to book yet: show the way in.
  const needsSetup = bookingsOn && !!dayView && dayView.facilities.length === 0;
  const facilityWord = (settings.facility_term_singular || "Turf").toLowerCase();
  const todaysBookings = (dayView?.facilities ?? [])
    .flatMap((f) => f.bookings.map((b) => ({ ...b, facility_name: f.facility_name })))
    .filter((b) => b.status !== "Cancelled")
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));

  // ── Derived values ────────────────────────────────────────────────────────

  const activeMembersCount: number = members.length;

  const incomeByMonth = incomeSeries.map((r) => Number(r.data?.message?.income) || 0);
  const expensesByMonth = months.map((m) =>
    expensesList
      .filter((e) => (e.date ?? "").startsWith(m.key))
      .reduce((sum, e) => sum + (Number(e.amount) || 0), 0)
  );
  const keptByMonth = months.map((_, i) => incomeByMonth[i] - expensesByMonth[i]);

  const totalIncome: number = incomeByMonth[5];
  const totalExpenses: number = expensesByMonth[5];
  const netPosition: number = totalIncome - totalExpenses;

  const totalOverdue: number = overdue.reduce((sum, s) => sum + (Number(s.balance_due) || 0), 0);
  const totalPartial: number = partial.reduce((sum, s) => sum + (Number(s.balance_due) || 0), 0);
  const bookingBalance: number = Number(owedBookings?.total) || 0;
  const bookingsOwing = owedBookings?.rows ?? [];

  const toCollect = totalOverdue + totalPartial + bookingBalance;
  const owingCount = overdue.length + partial.length + bookingsOwing.length;
  // Of everything due this month, how much has actually arrived.
  const recovered =
    totalIncome + toCollect > 0 ? Math.round((100 * totalIncome) / (totalIncome + toCollect)) : 0;

  const stages = [
    ...(membershipsOn
      ? [
          { name: "Overdue", count: overdue.length, lit: overdue.length > 0 },
          { name: "Part-paid", count: partial.length, lit: partial.length > 0 },
        ]
      : []),
    ...(bookingsOn
      ? [
          { name: "Bookings unpaid", count: bookingsOwing.length, lit: bookingsOwing.length > 0 },
          {
            name: "Bookings today",
            count: dayView?.totals.bookings ?? 0,
            lit: (dayView?.totals.bookings ?? 0) > 0,
          },
        ]
      : []),
    ...(membershipsOn
      ? [
          {
            name: "Renewals due",
            count: renewalsDueSoon.length + renewalsOverdue.length,
            lit: renewalsOverdue.length > 0,
          },
        ]
      : []),
  ];

  // The few things worth doing first, money before everything else.
  const upNext: UpNext[] = [
    ...bookingsOwing.slice(0, membershipsOn ? 2 : 5).map((b) => ({
      key: `bk-${b.name}`,
      href: "/bookings",
      icon: "/bookings",
      on: true,
      title: b.customer_name,
      sub: `${b.facility_name} · ${formatShortDate(b.booking_date)} · balance unpaid`,
      amount: b.balance,
      cta: "Collect",
    })),
    ...overdue.slice(0, 3).map((s) => ({
      key: `od-${s.name}`,
      href: `/subscriptions/${s.name}`,
      icon: "/collections",
      on: true,
      title: s.member_name ?? s.name,
      sub: [s.membership_plan, s.month ? `${s.month} unpaid` : "unpaid"].filter(Boolean).join(" · "),
      amount: Number(s.balance_due) || 0,
      cta: "Collect",
    })),
    ...partial.slice(0, 1).map((s) => ({
      key: `pt-${s.name}`,
      href: `/subscriptions/${s.name}`,
      icon: "/collections",
      on: false,
      title: s.member_name ?? s.name,
      sub: [s.membership_plan, "part-paid"].filter(Boolean).join(" · "),
      amount: Number(s.balance_due) || 0,
      cta: "Collect",
    })),
    ...[...renewalsOverdue, ...renewalsDueSoon].slice(0, 2).map((r) => ({
      key: `rn-${r.subscription}`,
      href: `/members/${r.member}`,
      icon: "/renewals",
      on: r.days_until < 0,
      title: r.member_name ?? r.member,
      sub: [
        r.membership_plan,
        r.days_until < 0 ? `lapsed ${Math.abs(r.days_until)} days ago` : `renews in ${r.days_until} days`,
      ]
        .filter(Boolean)
        .join(" · "),
      cta: "Renew",
    })),
    ...followupsDue.slice(0, 2).map((f) => ({
      key: `fu-${f.enquiry}`,
      href: `/enquiries/${f.enquiry}`,
      icon: "/enquiries",
      on: false,
      title: f.full_name,
      sub:
        f.days_overdue > 0
          ? `enquiry · follow-up ${f.days_overdue} days late`
          : "enquiry · follow up today",
      cta: "Call",
    })),
    ...churnAbsent.slice(0, 1).map((r) => ({
      key: `ch-${r.member}`,
      href: `/members/${r.member}`,
      icon: "/churn-risk",
      on: false,
      title: r.member_name ?? r.member,
      sub: r.never_visited ? "never checked in" : `not seen for ${r.days_absent} days`,
      cta: "Reach out",
    })),
    ...assessmentsOverdue.slice(0, 1).map((r) => ({
      key: `as-${r.member}`,
      href: `/members/${r.member}`,
      icon: "/assessments",
      on: false,
      title: r.member_name ?? r.member,
      sub: `re-assessment ${Math.abs(r.days_until)} days late`,
      cta: "Measure",
    })),
  ].slice(0, 7);

  // Everything else that is waiting, as counts — one tap to the full list.
  const waiting = [
    { label: "Renewals", count: renewalsDueSoon.length + renewalsOverdue.length, href: "/renewals" },
    { label: "Follow-ups", count: followupsDue.length, href: "/enquiries" },
    { label: `Not seen ${churnThreshold}+ days`, count: churnAbsent.length, href: "/churn-risk" },
    { label: "Assessments late", count: assessmentsOverdue.length, href: "/assessments" },
  ].filter((w) => w.count > 0);

  // ── Presentation ──────────────────────────────────────────────────────────

  const hour = Number(
    now.toLocaleString("en-GB", { timeZone: "Asia/Kolkata", hour: "numeric", hour12: false })
  );
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const firstName = (session.fullName || "").trim().split(/\s+/)[0] || "there";

  const netFormatted: string =
    netPosition > 0
      ? `+₹${rupees(netPosition)}`
      : netPosition < 0
      ? `-₹${rupees(Math.abs(netPosition))}`
      : "₹0";

  const spark = (series: number[]) => {
    const max = Math.max(...series.map((v) => Math.abs(v)), 1);
    return series.map((v, i) => ({
      h: Math.max(3, Math.round((Math.abs(v) / max) * 30)),
      lit: i === series.length - 1,
    }));
  };

  const stats = [
    isTurf
      ? {
          label: "Bookings today",
          value: String(dayView?.totals.bookings ?? 0),
          note: dayView ? `${money(dayView.totals.hours)} hours on the sheet` : "no bookings yet",
          tone: "text-[#E6EDEA]",
          bars: null,
        }
      : {
          label: `Active ${(settings.member_term_plural ?? "Members").toLowerCase()}`,
          value: String(activeMembersCount),
          note: "on the books",
          tone: "text-[#E6EDEA]",
          bars: null,
        },
    {
      label: `${isCashBasis ? "Received" : "Billed"} in ${currentMonthName}`,
      value: `₹${rupees(totalIncome)}`,
      note:
        totalIncome > 0
          ? `${months[4].label} was ₹${rupees(incomeByMonth[4])}`
          : `nothing recorded yet · ${months[4].label} was ₹${rupees(incomeByMonth[4])}`,
      tone: "text-[#34D399]",
      bars: spark(incomeByMonth),
    },
    {
      label: `Spent in ${currentMonthName}`,
      value: `₹${rupees(totalExpenses)}`,
      note:
        totalExpenses > 0
          ? `${months[4].label} was ₹${rupees(expensesByMonth[4])}`
          : `no expenses entered for ${currentMonthName} yet`,
      tone: "text-[#E6EDEA]",
      bars: spark(expensesByMonth),
    },
    {
      label: `Kept in ${currentMonthName}`,
      value: netFormatted,
      note: "received − spent",
      tone:
        netPosition > 0 ? "text-[#34D399]" : netPosition < 0 ? "text-[#F87171]" : "text-[#8A9791]",
      bars: spark(keptByMonth),
    },
  ];

  const chartMax = Math.max(...incomeByMonth, ...expensesByMonth, 1);
  const ring = Math.round((recovered / 100) * 327);

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col gap-5 sm:gap-7">
      {/* Greeting, and which month is on screen */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-[22px] sm:text-[26px] font-medium text-[#E6EDEA] leading-tight">
            {greeting}, {firstName}
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5">
            {currentMonthName} {year} · {isCashBasis ? "cash basis" : "accrual basis"}
            {branch ? ` · ${branch} only` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-[#232D28] overflow-x-auto ng-noscrollbar min-w-0">
            {[
              { label: "This month", value: 0 },
              { label: "Last month", value: -1 },
              { label: "2 months ago", value: -2 },
            ].map((tab) => (
              <Link
                key={tab.value}
                href={tab.value ? `/dashboard?month=${tab.value}` : "/dashboard"}
                aria-current={monthOffset === tab.value ? "page" : undefined}
                className={`px-3 min-h-[40px] text-[13px] whitespace-nowrap shrink-0 flex items-center border-l border-[#232D28] first:border-l-0 transition-colors ${
                  monthOffset === tab.value
                    ? "text-[#34D399] shadow-[inset_0_0_0_1px_#34D399] bg-[#34D399]/[0.08]"
                    : "text-[#8A9791] hover:text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.05]"
                }`}
              >
                {tab.label}
              </Link>
            ))}
          </div>
          <Link
            href={isTurf ? "/bookings" : "/collections"}
            className="ng-btn ng-btn-primary hidden sm:inline-flex text-[13px]"
          >
            <span aria-hidden="true" className="text-base leading-none">+</span>
            {isTurf ? "New booking" : "Record payment"}
          </Link>
        </div>
      </div>

      {/* Install the app on this phone / switch reminders on. Shows only when
          there is something to do, and stays away for two weeks once dismissed. */}
      <DeviceSetup variant="card" />

      {/* First day: nothing to book yet. Three steps, in the order they are needed. */}
      {needsSetup && (
        <section className="ng-card p-4 sm:p-6 flex flex-col gap-4">
          <div>
            <div className="ng-kicker !text-[#34D399]">Get set up</div>
            <h2 className="text-lg font-medium text-[#E6EDEA] mt-1.5">
              Three steps and you can take your first booking
            </h2>
          </div>
          <ol className="flex flex-col gap-2">
            {[
              {
                n: 1,
                title: `Add your ${facilityWord}`,
                body: "Its name, the price for an hour and when it is open.",
                href: "/facilities",
                cta: `Add ${facilityWord}`,
                done: false,
                main: true,
              },
              {
                n: 2,
                title: "Add the booking apps you use",
                body: "Only if customers also book and pay through an app such as Turf Town.",
                href: "/payouts",
                cta: appsSetUp ? "Done" : "Add an app",
                done: appsSetUp,
                main: false,
              },
              {
                n: 3,
                title: "Take a booking",
                body: "Tap a free slot on the day sheet, take the advance, done.",
                href: "/bookings",
                cta: "Open bookings",
                done: false,
                main: false,
              },
            ].map((step) => (
              <li
                key={step.n}
                className="flex items-center gap-3 sm:gap-4 rounded-lg bg-[#0F1512] px-3.5 py-3"
              >
                <span
                  className={`ng-chip font-mono text-sm ${step.main || step.done ? "ng-chip-on" : ""}`}
                >
                  {step.done ? "✓" : step.n}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-[15px] text-[#E6EDEA]">{step.title}</div>
                  <div className="text-xs text-[#8A9791]">{step.body}</div>
                </div>
                <Link
                  href={step.href}
                  className={`ng-btn ${step.main ? "ng-btn-primary" : "ng-btn-secondary"} text-[13px]`}
                >
                  {step.cta}
                </Link>
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* The one number that matters today */}
      <section className="ng-hero flex flex-col gap-6 p-5 sm:p-9 md:flex-row md:items-center md:gap-11">
        <div className="flex flex-col gap-3 flex-1 min-w-0">
          <div className="ng-kicker !text-[#34D399]">To collect</div>
          <div className="font-mono text-[40px] sm:text-[52px] leading-none tracking-[-0.025em] text-[#E6EDEA]">
            ₹{rupees(toCollect)}
          </div>
          <div className="text-sm text-[#8A9791]">
            {toCollect > 0
              ? `across ${owingCount} unpaid ${owingCount === 1 ? "payment" : "payments"}`
              : "Every payment due so far has been collected."}
          </div>
          <div className="flex flex-wrap gap-2 mt-2">
            <Link
              href={membershipsOn ? "/collections" : "/bookings"}
              className="ng-btn ng-btn-primary flex-1 sm:flex-none !min-h-[44px] px-[18px]"
            >
              {membershipsOn
                ? toCollect > 0
                  ? "Start collecting"
                  : "Money to collect"
                : toCollect > 0
                ? "Collect balances"
                : "Open bookings"}
              <span aria-hidden="true">→</span>
            </Link>
            {!membershipsOn ? (
              <Link href="/expenses/new" className="ng-btn ng-btn-ghost !min-h-[44px]">
                Add an expense
              </Link>
            ) : bookingsOn ? (
              <Link href="/bookings" className="ng-btn ng-btn-ghost !min-h-[44px]">
                Today&apos;s bookings
              </Link>
            ) : (
              <Link href="/renewals" className="ng-btn ng-btn-ghost !min-h-[44px]">
                Renewals
              </Link>
            )}
          </div>
        </div>

        <div className="flex items-center gap-6 sm:gap-7">
          <div className="relative w-[104px] h-[104px] sm:w-28 sm:h-28 flex-none">
            <svg viewBox="0 0 120 120" className="w-full h-full -rotate-90">
              <circle cx="60" cy="60" r="52" fill="none" stroke="#1A211E" strokeWidth="10" />
              <circle
                cx="60"
                cy="60"
                r="52"
                fill="none"
                stroke="#34D399"
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={`${ring} 327`}
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-0.5">
              <span className="font-mono text-xl text-[#E6EDEA]">{recovered}%</span>
              <span className="text-[9px] tracking-[0.08em] uppercase text-[#8A9791]">
                collected
              </span>
            </div>
          </div>
          <div className="flex flex-col gap-3 flex-1 min-w-[150px]">
            {stages.map((st) => (
              <div key={st.name} className="flex items-center gap-2.5">
                <span
                  className={`w-[7px] h-[7px] flex-none rounded-full ${
                    st.lit ? "bg-[#34D399]" : "bg-[#434D49]"
                  }`}
                />
                <span className="text-[13px] text-[#8A9791]">{st.name}</span>
                <span className="font-mono ml-auto text-[13px] text-[#E6EDEA]">{st.count}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* The month in four figures */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-5">
        {stats.map((s, i) => (
          <div
            key={s.label}
            className="ng-card ng-rise flex flex-col gap-3 p-4 sm:px-[26px] sm:py-6 min-w-0"
            style={{ animationDelay: `${i * 60}ms` }}
          >
            <div className="ng-kicker">{s.label}</div>
            <div className="flex items-end justify-between gap-3">
              <div
                className={`font-mono text-[22px] sm:text-[28px] xl:text-[30px] leading-none whitespace-nowrap ${s.tone}`}
              >
                {s.value}
              </div>
              {s.bars && s.value.length <= 9 && (
                <div className="hidden min-[420px]:flex items-end gap-1 h-[30px]" aria-hidden="true">
                  {s.bars.map((b, j) => (
                    <div
                      key={j}
                      className={`w-1.5 rounded-[1px] ${b.lit ? "bg-[#34D399]" : "bg-[#2C3531]"}`}
                      style={{ height: `${b.h}px` }}
                    />
                  ))}
                </div>
              )}
            </div>
            <div className="text-xs leading-[1.45] text-[#8A9791]">{s.note}</div>
          </div>
        ))}
      </section>

      {/* Slot bookings: what is on the sheet today */}
      {bookingsOn && (
        <section className="ng-card overflow-hidden">
          <div className="flex items-baseline gap-3 px-4 sm:px-[22px] py-4 border-b border-[#232D28]">
            <h2 className="text-base font-medium text-[#E6EDEA]">Today on the sheet</h2>
            <span className="text-xs text-[#8A9791]">
              {todaysBookings.length} {todaysBookings.length === 1 ? "booking" : "bookings"}
              {dayView && dayView.totals.balance > 0
                ? ` · ₹${money(dayView.totals.balance)} still to take`
                : ""}
            </span>
            <Link href="/bookings" className="ng-btn ng-btn-ghost ml-auto !min-h-[32px] text-[13px]">
              Open
            </Link>
          </div>
          {heldByApps > 0 && (
            <Link
              href="/payouts"
              className="flex items-center justify-between gap-3 px-4 sm:px-[22px] py-3 border-b border-[#232D28] text-[13px] text-[#8A9791] hover:bg-[#E6EDEA]/[0.04] transition-colors"
            >
              <span>Paid through booking apps, not in your bank yet</span>
              <span className="font-mono text-[#FBBF24] whitespace-nowrap">
                ₹{money(heldByApps)} ›
              </span>
            </Link>
          )}
          {todaysBookings.length === 0 ? (
            <div className="px-5 py-8 text-center text-sm text-[#8A9791]">
              Nothing booked for today yet.
            </div>
          ) : (
            <ul>
              {todaysBookings.slice(0, 5).map((b) => (
                <li
                  key={b.name}
                  className="flex items-center gap-3 px-4 sm:px-[22px] py-3 border-b border-[#E6EDEA]/[0.05] last:border-b-0"
                >
                  <span className="font-mono text-[13px] text-[#E6EDEA] w-[68px] flex-none">
                    {clock(b.start_time)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-[#E6EDEA] truncate">{b.customer_name}</div>
                    <div className="text-xs text-[#8A9791] truncate">
                      {b.facility_name} · {b.duration_mins} min
                    </div>
                  </div>
                  {b.balance > 0 ? (
                    <span className="ng-tag ng-tag-warn font-mono">₹{money(b.balance)} due</span>
                  ) : (
                    <span className="ng-tag ng-tag-on">Paid</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* What to do first */}
      {upNext.length > 0 && (
        <section className="flex flex-col gap-2.5 sm:gap-3.5">
          <div className="flex items-baseline gap-3 px-0.5">
            <h2 className="text-base font-medium text-[#E6EDEA]">Up next</h2>
            <span className="text-xs text-[#8A9791]">
              {upNext.length} {upNext.length === 1 ? "item" : "items"}
            </span>
            <Link
              href={membershipsOn ? "/collections" : "/bookings"}
              className="ng-btn ng-btn-ghost ml-auto !min-h-[32px] text-[13px]"
            >
              See all
            </Link>
          </div>
          {upNext.map((u, i) => (
            <Link
              key={u.key}
              href={u.href}
              className="ng-card ng-rise flex items-center gap-3 sm:gap-[18px] px-4 py-3.5 sm:px-[22px] sm:py-[18px] !rounded-lg hover:bg-[#171F1B] transition-colors"
              style={{ animationDelay: `${i * 45}ms` }}
            >
              <span className={`ng-chip ${u.on ? "ng-chip-on" : ""}`}>
                <NavIcon href={u.icon} className="w-4 h-4" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-[15px] text-[#E6EDEA] truncate">{u.title}</div>
                <div className="text-[12.5px] text-[#8A9791] truncate">{u.sub}</div>
              </div>
              {u.amount !== undefined && (
                <div className="font-mono text-[15px] text-[#E6EDEA] whitespace-nowrap">
                  ₹{money(u.amount)}
                </div>
              )}
              <span className="ng-btn ng-btn-secondary hidden sm:inline-flex min-w-[104px] !min-h-[36px] text-[13px]">
                {u.cta}
              </span>
              <span className="sm:hidden text-[#8A9791]" aria-hidden="true">
                ›
              </span>
            </Link>
          ))}
          {waiting.length > 0 && (
            <div className="flex flex-wrap gap-2 pt-1">
              {waiting.map((w) => (
                <Link
                  key={w.href}
                  href={w.href}
                  className="inline-flex items-center gap-2 min-h-[36px] px-3 rounded-lg border border-[#232D28] text-[13px] text-[#8A9791] hover:text-[#E6EDEA] hover:border-[#34D399] transition-colors"
                >
                  {w.label}
                  <span className="font-mono text-[#E6EDEA]">{w.count}</span>
                </Link>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Six months, money in beside money out */}
      <section className="ng-card flex flex-col gap-5 p-4 sm:px-[30px] sm:py-7">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="text-base font-medium text-[#E6EDEA]">In and out</h2>
          <span className="text-xs text-[#8A9791]">last 6 months</span>
          <div className="flex gap-5 text-[11px] text-[#8A9791] ml-auto">
            <span className="flex items-center gap-1.5">
              <span className="w-[9px] h-[9px] rounded-sm bg-[#34D399]" />
              {isCashBasis ? "Received" : "Billed"}
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-[9px] h-[9px] rounded-sm bg-[#2C3531]" />
              Spent
            </span>
          </div>
        </div>
        <div className="flex items-end gap-2 sm:gap-[18px] h-[150px]">
          {months.map((m, i) => (
            <div
              key={m.key}
              className="flex-1 flex flex-col items-center justify-end gap-2 h-full min-w-0"
              title={`${m.label}: ₹${money(incomeByMonth[i])} in, ₹${money(expensesByMonth[i])} out`}
            >
              <div className="flex items-end justify-center gap-1 sm:gap-1.5 w-full h-full">
                <div
                  className={`ng-bar-in w-3 sm:w-4 rounded-t-[3px] ${
                    i === 5 ? "bg-[#34D399]" : "bg-[#059669]"
                  }`}
                  style={{
                    height: `${Math.max(1.5, (incomeByMonth[i] / chartMax) * 100)}%`,
                    animationDelay: `${i * 50}ms`,
                  }}
                />
                <div
                  className="ng-bar-in w-3 sm:w-4 rounded-t-[3px] bg-[#2C3531]"
                  style={{
                    height: `${Math.max(1.5, (expensesByMonth[i] / chartMax) * 100)}%`,
                    animationDelay: `${i * 50}ms`,
                  }}
                />
              </div>
              <span className="text-[11px] text-[#8A9791]">{m.label}</span>
            </div>
          ))}
        </div>
      </section>

      {/* ── Discounts given (DS-6) ── */}
      {discountsGiven && discountsGiven.given > 0 && (
        <section className="flex flex-wrap items-center gap-4 sm:gap-5 px-4 py-4 sm:px-[26px] sm:py-[22px] rounded-xl border border-dashed border-[#E6EDEA]/[0.16]">
          <span className="ng-chip ng-chip-on">
            <NavIcon href="/discounts" className="w-4 h-4" />
          </span>
          <div className="min-w-[200px] flex-1">
            <div className="text-sm text-[#E6EDEA]">
              <span className="font-mono">₹{money(discountsGiven.given)}</span> given away in
              discounts
            </div>
            <div className="text-xs text-[#8A9791]">
              {discountsGiven.given_percent}% of {currentMonthName} fees, across{" "}
              {discountsGiven.members} {discountsGiven.members === 1 ? "member" : "members"}
            </div>
          </div>
          <Link href="/discounts" className="ng-btn ng-btn-secondary text-[13px]">
            See where it went
          </Link>
        </section>
      )}

      {/* ── Latest entries ── */}
      <div
        className={`grid grid-cols-1 gap-3 sm:gap-5 ${membershipsOn ? "lg:grid-cols-2" : ""}`}
      >
        {membershipsOn && (
        <section className="ng-card overflow-hidden">
          <div className="px-4 sm:px-[22px] py-4 border-b border-[#232D28] flex items-center justify-between gap-3">
            <h2 className="text-sm font-medium text-[#E6EDEA]">Recent subscriptions</h2>
            <Link href="/subscriptions" className="ng-btn ng-btn-ghost !min-h-[32px] text-[13px]">
              See all
            </Link>
          </div>

          {recentSubs.length === 0 ? (
            <div className="px-5 py-8 text-center text-[#8A9791] text-sm">No subscriptions yet</div>
          ) : (
            <ul>
              {recentSubs.map((sub) => (
                <li
                  key={sub.name}
                  className="border-b border-[#E6EDEA]/[0.05] last:border-b-0 hover:bg-[#E6EDEA]/[0.04] transition-colors"
                >
                  <Link
                    href={`/subscriptions/${sub.name}`}
                    className="px-4 sm:px-[22px] py-3 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-[#E6EDEA] text-sm truncate">{sub.member_name ?? sub.name}</p>
                      <p className="text-[#8A9791] text-xs truncate">
                        {[sub.month, sub.membership_plan].filter(Boolean).join(" · ") || "—"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {Number(sub.balance_due) > 0 && (
                        <span className="font-mono text-[13px] text-[#E6EDEA]">
                          ₹{money(Number(sub.balance_due))} due
                        </span>
                      )}
                      <span className={statusTag(sub.status)}>{sub.status}</span>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        )}

        <section className="ng-card overflow-hidden">
          <div className="px-4 sm:px-[22px] py-4 border-b border-[#232D28] flex items-center justify-between gap-3">
            <h2 className="text-sm font-medium text-[#E6EDEA]">Recent expenses</h2>
            <Link href="/expenses" className="ng-btn ng-btn-ghost !min-h-[32px] text-[13px]">
              See all
            </Link>
          </div>

          {recentExpenses.length === 0 ? (
            <div className="px-5 py-8 text-center text-[#8A9791] text-sm">No expenses yet</div>
          ) : (
            <ul>
              {recentExpenses.map((exp) => (
                <li
                  key={exp.name}
                  className="border-b border-[#E6EDEA]/[0.05] last:border-b-0 hover:bg-[#E6EDEA]/[0.04] transition-colors"
                >
                  <Link
                    href={`/expenses/${exp.name}`}
                    className="px-4 sm:px-[22px] py-3 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-[#E6EDEA] text-sm truncate">
                        {exp.vendor || exp.category || "—"}
                      </p>
                      <p className="text-[#8A9791] text-xs truncate">
                        {[exp.vendor ? exp.category : null, formatShortDate(exp.date)]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                    <span className="font-mono text-sm text-[#E6EDEA] shrink-0">
                      ₹{fmt(Number(exp.amount) || 0)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
