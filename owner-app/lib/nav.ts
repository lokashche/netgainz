/**
 * The menu, built from what the business actually does.
 *
 * NetGainZ has three jobs a business can switch on, and the menu shows only the
 * ones in use:
 *
 *   - **Memberships** — members, plans, fees, renewals, classes, coaches.
 *   - **Bookings**    — a turf, court or room rented by the slot.
 *   - **Shop**        — drinks, snacks, supplements over a counter.
 *
 * A **Gym** always has Memberships; Bookings and Shop are extras it can add.
 * A **Sports Turf** always has Bookings; it gets Memberships only if it says it
 * also sells them (a coaching academy, monthly teams). Without that, a turf
 * owner sees eight or nine rows instead of thirty — the gym screens are not
 * theirs to wade through.
 *
 * Nothing is removed from the app: a hidden screen still opens by its address.
 */

import type { Role } from "./types";

export type NavItem = {
  href: string;
  label: string;
  /** Other addresses that belong to this tab. */
  also?: string[];
};
export type NavGroup = { key: string; label: string; items: NavItem[] };

export type NavInput = {
  vertical?: string;
  role?: Role;
  bookingsEnabled?: boolean;
  /** Drinks / snacks / supplements over the counter — any kind of business. */
  shopEnabled?: boolean;
  /** Only asked of a turf: does it also sell memberships or run coaching? */
  membershipsEnabled?: boolean;
  classTermSingular: string;
  classTermPlural: string;
  memberTermPlural: string;
  facilityTermPlural: string;
};

export type Nav = {
  /** Direct links shown before the groups on a wide screen. */
  lead: NavItem[];
  groups: NavGroup[];
  /** Direct links shown after the groups. */
  tail: NavItem[];
  /** The four daily screens on a phone's bottom bar ("More" is added by the bar). */
  tabs: NavItem[];
  isTurf: boolean;
  /** A raised button in the middle of the phone bar, in place of "More". */
  action?: NavItem;
  /** What the phone's top menu lists, when the bar already holds the rest. */
  drawer?: NavItem[];
  /** Settings is written for gyms and turfs; a props business has nothing on it yet. */
  hideSettings?: boolean;
};

export const TURF_VERTICAL = "Sports Turf";
/** Buys props, sells them, collects and pays: one tab for each side. */
export const PROPS_VERTICAL = "Event Props";
/** Every kind of business. Must match the options of Business Settings.vertical on the backend. */
export const VERTICALS = [
  "Gym",
  "Yoga Studio",
  "Pilates Studio",
  "CrossFit Box",
  "Martial Arts",
  "Dance School",
  "Music School",
  "Sports Academy",
  TURF_VERTICAL,
  PROPS_VERTICAL,
  "Coaching Centre",
  "Other",
];

/** Which of the three jobs this business has switched on. */
export function modules(input: {
  vertical?: string;
  bookingsEnabled?: boolean;
  shopEnabled?: boolean;
  membershipsEnabled?: boolean;
}) {
  const isTurf = input.vertical === TURF_VERTICAL;
  return {
    isTurf,
    bookings: isTurf || !!input.bookingsEnabled,
    shop: !!input.shopEnabled,
    memberships: !isTurf || !!input.membershipsEnabled,
  };
}

export function buildNav(input: NavInput): Nav {
  const on = modules(input);

  const dashboard: NavItem = { href: "/dashboard", label: "Dashboard" };
  const bookings: NavItem = { href: "/bookings", label: "Bookings" };
  const shop: NavItem = { href: "/shop", label: "Shop" };
  const facilities: NavItem = { href: "/facilities", label: input.facilityTermPlural };
  const shopProducts: NavItem = { href: "/shop-products", label: "Shop Products" };
  const payouts: NavItem = { href: "/payouts", label: "App Payouts" };
  const expenses: NavItem = { href: "/expenses", label: "Expenses" };
  // What the business owns: machines, the pitch, lights, gear. Every kind of business.
  const equipment: NavItem = { href: "/equipment", label: "Equipment" };
  // One list of people for every kind of business; a member is on it as themselves.
  const people: NavItem[] = [
    { href: "/customers", label: "Customers" },
    { href: "/suppliers", label: "Suppliers" },
  ];

  // ── Event props: selling on one side, buying on the other ─────────────────
  if (input.vertical === PROPS_VERTICAL) {
    const home: NavItem = { href: "/home", label: "Home" };
    const sales: NavItem = { href: "/bills", label: "Sales", also: ["/orders", "/estimates", "/customers"] };
    const purchases: NavItem = { href: "/purchases", label: "Purchases", also: ["/suppliers"] };
    const stock: NavItem = { href: "/goods", label: "Stock" };
    const onBills: NavItem = { href: "/business", label: "Invoice settings" };
    const newBill: NavItem = { href: "/bills/new", label: "Invoice" };
    const [customers, suppliers] = people;
    const reports: NavItem = { href: "/reports", label: "Reports" };
    const plain = { isTurf: false, hideSettings: true, groups: [], tail: [] };
    // Staff see their own side of the shop.
    if (input.role === "sales") {
      const lead = [home, { ...sales, also: ["/orders", "/estimates"] }, stock, customers];
      return { ...plain, lead, tabs: lead, action: newBill };
    }
    if (input.role === "purchases") {
      const lead = [{ ...purchases, also: [] }, suppliers, stock];
      return { ...plain, lead, tabs: lead, action: { href: "/purchases/new", label: "Bill" } };
    }
    if (input.role === "accountant") {
      const tabs = [home, sales, purchases, stock];
      return { ...plain, lead: [...tabs, expenses, reports], tabs, drawer: [...people, expenses, reports] };
    }
    const staff: NavItem = { href: "/staff", label: "Staff" };
    return {
      isTurf: false,
      hideSettings: true,
      lead: [home, sales, purchases, stock, expenses, reports],
      groups: [],
      tail: [staff, onBills],
      tabs: [home, sales, purchases, stock],
      action: newBill,
      drawer: [...people, expenses, reports, staff, onBills],
    };
  }
  const categories: NavItem = { href: "/expense-categories", label: "Categories" };
  const branches: NavItem = { href: "/branches", label: "Branches" };
  const staff: NavItem = { href: "/staff", label: "Staff" };
  const tail: NavItem[] = [
    { href: "/profit-first", label: "Profit First" },
    // Stage 11.4: every report, one page.
    { href: "/reports", label: "Reports" },
  ];

  const classes: NavItem[] = [
    { href: "/classes", label: input.classTermPlural },
    { href: "/schedules", label: `${input.classTermSingular} Schedules` },
  ];

  // ── A turf that does not sell memberships: the short menu ────────────────
  if (on.isTurf && !on.memberships) {
    return {
      isTurf: true,
      lead: [dashboard, bookings, ...(on.shop ? [shop] : [])],
      groups: [
        { key: "money", label: "Money", items: [...people, expenses, payouts] },
        {
          key: "setup",
          label: "Setup",
          items: [
            facilities,
            ...(on.shop ? [shopProducts] : []),
            equipment,
            categories,
            branches,
            staff,
          ],
        },
      ],
      tail,
      tabs: [
        { href: "/dashboard", label: "Home" },
        bookings,
        on.shop ? shop : expenses,
        { href: "/profit-first", label: "Profit" },
      ],
    };
  }

  // ── Everyone else: the membership menu, plus whichever extras are on ─────
  const setup: NavItem[] = [
    ...(on.bookings ? [facilities] : []),
    { href: "/members", label: input.memberTermPlural },
    { href: "/coaches", label: "Coaches" },
    { href: "/programs", label: "Programs" },
    { href: "/plans", label: "Plans" },
    ...(on.shop ? [shopProducts] : []),
    equipment,
    { href: "/offers", label: "Offers" },
    categories,
    // Stage 10.1: the business's locations.
    branches,
    // Stage 10.4: logins, and which branches they may see.
    staff,
  ];

  const cashflow: NavItem[] = [
    { href: "/subscriptions", label: "Subscriptions" },
    // Where the daily money reminder points: one line per unpaid part.
    { href: "/collections", label: "Money to Collect" },
    ...people,
    // Booking apps hold what customers pay them; this is where it is matched to the bank.
    ...(on.bookings ? [payouts] : []),
    expenses,
    { href: "/discounts", label: "Discounts" },
    // Go-live: members loaded from the business's own records are not billed
    // until the owner switches them on here.
    { href: "/billing", label: "Start Billing" },
  ];

  const operations: NavItem[] = on.isTurf
    ? [
        bookings,
        ...(on.shop ? [shop] : []),
        { href: "/enquiries", label: "Enquiries" },
        ...classes,
        { href: "/commissions", label: "Commissions" },
        { href: "/renewals", label: "Renewals" },
        { href: "/data-load", label: "Load Records" },
      ]
    : [
        ...(on.bookings ? [bookings] : []),
        ...(on.shop ? [shop] : []),
        { href: "/enquiries", label: "Enquiries" },
        { href: "/check-in", label: "Check-in" },
        { href: "/packs", label: "Packs" },
        { href: "/day-pass", label: "Day Pass" },
        ...classes,
        { href: "/attendance", label: "Attendance" },
        { href: "/churn-risk", label: "Churn Risk" },
        { href: "/assessments", label: "Assessments" },
        { href: "/commissions", label: "Commissions" },
        { href: "/renewals", label: "Renewals" },
        // TL-1: loading the business's own register, in the owner app.
        { href: "/data-load", label: "Load Records" },
      ];

  return {
    isTurf: on.isTurf,
    lead: [dashboard, ...(on.isTurf ? [bookings] : [])],
    groups: [
      { key: "setup", label: "Setup", items: setup },
      { key: "cashflow", label: "Cashflow", items: cashflow },
      { key: "operations", label: "Operations", items: operations },
    ],
    tail,
    tabs: on.isTurf
      ? [
          { href: "/dashboard", label: "Home" },
          bookings,
          { href: "/collections", label: "Money" },
          on.shop ? shop : expenses,
        ]
      : [
          { href: "/dashboard", label: "Home" },
          { href: "/collections", label: "Money" },
          { href: "/check-in", label: "Check-in" },
          { href: "/members", label: input.memberTermPlural },
        ],
  };
}
