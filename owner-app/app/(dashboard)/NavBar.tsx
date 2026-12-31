"use client";

import { useState, useRef, useEffect } from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import LogoutButton from "./LogoutButton";
import NavIcon from "@/app/components/NavIcon";
import BranchSwitcher from "@/app/components/BranchSwitcher";
import { buildNav, type NavItem } from "@/lib/nav";
import type { Role } from "@/lib/types";

/* v3 look: no bar fill, no border — the header is the page ground at 90%,
   blurred, so content slides under it. The page you are on is a soft green
   tint, never a solid block. */

const linkClass =
  "text-sm px-2.5 py-[7px] rounded-lg text-[#9CAAA4] hover:text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.06] transition-colors";

const activeLinkClass =
  "text-sm px-2.5 py-[7px] rounded-lg text-[#D1FAE5] bg-[#34D399]/[0.14]";

function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** A tab is also lit on the screens that sit under it. */
const holds = (pathname: string, it: NavItem) =>
  [it.href, ...(it.also ?? [])].some((href) => isActive(pathname, href));

/* ── Desktop / tablet: a drop-down per group ────────────────────────── */

function NavGroup({
  label,
  items,
  pathname,
  align = "left",
}: {
  label: string;
  items: NavItem[];
  pathname: string;
  /* Groups near the right edge open leftwards so the menu stays on screen
     on a narrow tablet. */
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const groupActive = items.some((it) => isActive(pathname, it.href));

  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    }
    if (open) document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={`${groupActive || open ? activeLinkClass : linkClass} inline-flex items-center gap-1.5 whitespace-nowrap`}
      >
        {label}
        <svg
          className={`w-[11px] h-[11px] opacity-70 transition-transform ${open ? "rotate-180" : ""}`}
          viewBox="0 0 12 12"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M3 4.5L6 7.5L9 4.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <div
          role="menu"
          className={`ng-sheet absolute ${align === "right" ? "right-0" : "left-0"} mt-2 w-[min(236px,calc(100vw-2rem))] max-h-[74vh] overflow-y-auto rounded-lg p-1.5 z-20`}
        >
          {items.map((it) => {
            const active = isActive(pathname, it.href);
            return (
              <Link
                key={it.href}
                href={it.href}
                role="menuitem"
                onClick={() => setOpen(false)}
                className={`flex items-center gap-[11px] px-[11px] py-[9px] rounded text-sm transition-colors ${
                  active
                    ? "text-[#D1FAE5] bg-[#34D399]/[0.14]"
                    : "text-[#E6EDEA]/80 hover:text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.06]"
                }`}
              >
                <NavIcon
                  href={it.href}
                  className={`w-4 h-4 ${active ? "text-[#34D399]" : "text-[#8A9791]"}`}
                />
                {it.label}
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* ── Phone: one drawer, groups folded shut until you tap one ────────── */

function DrawerLink({
  item,
  active,
  onNavigate,
}: {
  item: NavItem;
  active: boolean;
  onNavigate: () => void;
}) {
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={`flex items-center gap-3 min-h-[46px] px-3 rounded-lg text-[15px] transition-colors ${
        active
          ? "text-[#D1FAE5] bg-[#34D399]/[0.14]"
          : "text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.05]"
      }`}
    >
      <NavIcon
        href={item.href}
        className={`w-[18px] h-[18px] ${active ? "text-[#34D399]" : "text-[#8A9791]"}`}
      />
      {item.label}
    </Link>
  );
}

function DrawerSection({
  label,
  items,
  pathname,
  open,
  onToggle,
  onNavigate,
}: {
  label: string;
  items: NavItem[];
  pathname: string;
  open: boolean;
  onToggle: () => void;
  onNavigate: () => void;
}) {
  // Expanding all three groups makes a 23-line list you have to scroll.
  // Folded, the whole menu fits one phone screen.
  const groupActive = items.some((it) => isActive(pathname, it.href));

  return (
    <div>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="w-full flex items-center justify-between gap-3 min-h-[48px] px-4 text-left transition-colors hover:bg-[#E6EDEA]/[0.05]"
      >
        <span
          className={`text-[11px] tracking-[0.14em] uppercase ${
            groupActive ? "text-[#34D399]" : "text-[#8A9791]"
          }`}
        >
          {label}
        </span>
        <span className="flex items-center gap-2 shrink-0">
          {/* A dot marks the group you are currently inside while it is shut. */}
          {groupActive && !open && (
            <span className="w-1.5 h-1.5 rounded-full bg-[#34D399]" aria-hidden="true" />
          )}
          <svg
            className={`w-4 h-4 text-[#8A9791] transition-transform ${open ? "rotate-180" : ""}`}
            viewBox="0 0 16 16"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M4 6L8 10L12 6"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
      </button>

      {open && (
        <div className="px-2 pb-2">
          {items.map((it) => (
            <DrawerLink
              key={it.href}
              item={it}
              active={isActive(pathname, it.href)}
              onNavigate={onNavigate}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function NavBar({
  fullName,
  classTermSingular,
  classTermPlural,
  memberTermPlural = "Members",
  facilityTermPlural = "Turfs",
  vertical,
  role,
  bookingsEnabled = false,
  shopEnabled = false,
  membershipsEnabled = false,
}: {
  fullName: string;
  classTermSingular: string;
  classTermPlural: string;
  memberTermPlural?: string;
  facilityTermPlural?: string;
  vertical?: string;
  role?: Role;
  bookingsEnabled?: boolean;
  shopEnabled?: boolean;
  membershipsEnabled?: boolean;
}) {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);

  // The menu follows the kind of business: a turf's daily screen is Bookings.
  const nav = buildNav({
    vertical,
    role,
    bookingsEnabled,
    shopEnabled,
    membershipsEnabled,
    classTermSingular,
    classTermPlural,
    memberTermPlural,
    facilityTermPlural,
  });

  // Which group holds the page you are on right now.
  const activeGroup =
    nav.groups.find((g) => g.items.some((it) => isActive(pathname, it.href)))?.key ?? null;

  // One group open at a time, so the menu always fits one screen.
  const [openSection, setOpenSection] = useState<string | null>(null);

  // Tapping a link navigates without unmounting the bar, so close by hand.
  const closeMenu = () => setMenuOpen(false);

  function toggleMenu() {
    if (menuOpen) {
      setMenuOpen(false);
      return;
    }
    // Opening: unfold the group you are already in, so you can see where
    // you are without hunting for it.
    setOpenSection(activeGroup);
    setMenuOpen(true);
  }

  // A route change always closes the drawer, however it was triggered —
  // a link, the back button, anything. Derived during render rather than in
  // an effect, so there is no second render pass showing a stale open menu.
  const [lastPath, setLastPath] = useState(pathname);
  if (lastPath !== pathname) {
    setLastPath(pathname);
    setMenuOpen(false);
  }

  // Escape closes it, and the page behind must not scroll under the drawer.
  useEffect(() => {
    if (!menuOpen) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setMenuOpen(false);
    }
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [menuOpen]);

  const settingsIcon = (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  );

  return (
    <nav className="sticky top-0 z-50">
      {/* The blurred ground is its own layer. A backdrop-filter on <nav> itself
          would make it the containing block for the fixed bottom bar below and
          pull that bar up into the header. */}
      <div
        className="absolute inset-0 -z-10 bg-[#0B100E]/90 backdrop-blur-[10px]"
        aria-hidden="true"
      />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center gap-x-2 lg:gap-x-[18px] justify-between">
        {/* Left: brand, then the full menu on tablet and up */}
        <div className="flex items-center gap-x-2 lg:gap-x-[18px] min-w-0">
          <Link
            href="/dashboard"
            className="font-bold text-[19px] tracking-[-0.01em] text-[#E6EDEA] whitespace-nowrap"
          >
            NetGain<span className="text-[#34D399]">Z</span>
          </Link>

          <div className="hidden md:flex items-center gap-x-0.5">
            {nav.lead.map((it) => (
              <Link
                key={it.href}
                href={it.href}
                className={`${holds(pathname, it) ? activeLinkClass : linkClass} whitespace-nowrap`}
              >
                {it.label}
              </Link>
            ))}
            {nav.groups.map((g, i) => (
              <NavGroup
                key={g.key}
                label={g.label}
                items={g.items}
                pathname={pathname}
                align={nav.groups.length > 2 && i === nav.groups.length - 1 ? "right" : "left"}
              />
            ))}
            {nav.tail.map((it) => (
              <Link
                key={it.href}
                href={it.href}
                className={`${isActive(pathname, it.href) ? activeLinkClass : linkClass} whitespace-nowrap`}
              >
                {it.label}
              </Link>
            ))}
          </div>
        </div>

        {/* Right: branch switcher, settings + who is signed in, and the phone menu button */}
        <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
          {nav.action && (
            // An upright tablet has no room for it beside the owner's menu.
            <Link
              href={nav.action.href}
              className={`ng-btn ng-btn-primary !hidden ${nav.tail.length ? "lg:!inline-flex" : "md:!inline-flex"}`}
            >
              + New {nav.action.label.toLowerCase()}
            </Link>
          )}
          {/* Stage 10.3: "All branches" or one — every list and figure follows it.
              Renders nothing for a one-branch business. */}
          <BranchSwitcher />
          {!nav.hideSettings && (
            <Link
              href="/settings"
              aria-label="Settings"
              className={`hidden md:inline-flex items-center justify-center w-9 h-9 rounded-lg border transition-colors ${
                isActive(pathname, "/settings")
                  ? "text-[#34D399] border-[#34D399] bg-[#34D399]/[0.12]"
                  : "text-[#E6EDEA] border-[#232D28] hover:border-[#34D399] hover:bg-[#34D399]/[0.12]"
              }`}
            >
              {settingsIcon}
            </Link>
          )}
          <span className="text-[13px] text-[#8A9791] hidden lg:inline truncate max-w-[12rem]">
            {fullName}
          </span>
          <div className="hidden md:block">
            <LogoutButton />
          </div>

          <button
            type="button"
            onClick={toggleMenu}
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            aria-controls="mobile-menu"
            className="md:hidden inline-flex items-center justify-center w-11 h-11 -mr-2 rounded-lg text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.06] transition-colors"
          >
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              aria-hidden="true"
            >
              {menuOpen ? (
                <>
                  <path d="M18 6 6 18" />
                  <path d="m6 6 12 12" />
                </>
              ) : (
                <>
                  <path d="M3 6h18" />
                  <path d="M3 12h18" />
                  <path d="M3 18h18" />
                </>
              )}
            </svg>
          </button>
        </div>
      </div>

      {/* Phone drawer. Sits under the bar, scrolls on its own, dims the page. */}
      {menuOpen && (
        <>
          <div
            className="md:hidden fixed inset-0 top-14 bg-black/60 z-30"
            onClick={closeMenu}
            aria-hidden="true"
          />
          <div
            id="mobile-menu"
            className="ng-sheet md:hidden absolute left-0 right-0 top-14 z-40 rounded-b-xl max-h-[calc(100dvh-3.5rem)] overflow-y-auto overscroll-contain"
          >
            <div className="pt-2 pb-[calc(4.5rem+env(safe-area-inset-bottom))]">
              <div className="px-2 pb-2">
                {(nav.drawer ?? [...nav.lead, ...nav.tail]).map((it) => (
                  <DrawerLink
                    key={it.href}
                    item={it}
                    active={isActive(pathname, it.href)}
                    onNavigate={closeMenu}
                  />
                ))}
              </div>

              <div className="border-t border-[#232D28]">
                {nav.groups.map((g) => (
                  <DrawerSection
                    key={g.key}
                    label={g.label}
                    items={g.items}
                    pathname={pathname}
                    open={openSection === g.key}
                    onToggle={() =>
                      setOpenSection((cur) => (cur === g.key ? null : g.key))
                    }
                    onNavigate={closeMenu}
                  />
                ))}
              </div>

              {/* Signed-in row, last so the menu reads top-to-bottom */}
              <div className="border-t border-[#232D28] px-2 pt-2">
                {!nav.hideSettings && (
                  <DrawerLink
                    item={{ href: "/settings", label: "Settings" }}
                    active={isActive(pathname, "/settings")}
                    onNavigate={closeMenu}
                  />
                )}
                <div className="flex items-center justify-between gap-3 px-3 min-h-[46px]">
                  <span className="text-sm text-[#8A9791] truncate">{fullName}</span>
                  <LogoutButton />
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ── Phone: the four daily screens, always within thumb reach ──
          Fixed to the bottom of the window. "More" opens the same drawer as
          the hamburger above. pb-[env(safe-area-inset-bottom)] keeps the row
          clear of the iPhone home bar — that is what viewportFit:"cover" in
          app/layout.tsx was for. */}
      <div className="md:hidden fixed bottom-0 left-0 right-0 z-50 bg-[#0F1512]/95 backdrop-blur-[10px] shadow-[0_-1px_0_#1F2A25] pb-[env(safe-area-inset-bottom)]">
        <div className="grid grid-flow-col auto-cols-fr">
          {nav.tabs.map((t, i) => {
            const active = holds(pathname, t);
            return (
              <Link
                key={t.href}
                href={t.href}
                style={nav.action && i >= 2 ? { order: 2 } : undefined}
                aria-current={active ? "page" : undefined}
                className={`relative flex flex-col items-center justify-center gap-1 min-h-[58px] px-1 py-1.5 transition-colors ${
                  active ? "text-[#34D399]" : "text-[#8A9791] active:bg-[#E6EDEA]/[0.05]"
                }`}
              >
                {/* A short solid mark over the tab you are on. */}
                {active && (
                  <span
                    className="absolute top-0 h-[2px] w-7 rounded-full bg-[#34D399]"
                    aria-hidden="true"
                  />
                )}
                <NavIcon href={t.href} className="w-[22px] h-[22px]" />
                <span className="text-[10px] font-medium leading-none truncate max-w-full">
                  {t.label}
                </span>
              </Link>
            );
          })}

          {nav.action && (
            <Link
              href={nav.action.href}
              style={{ order: 1 }}
              className="flex flex-col items-center justify-end gap-1 pb-1.5 text-[#34D399]"
            >
              <span className="-mt-5 grid place-items-center w-[52px] h-[52px] rounded-full bg-[#34D399] text-[#05291C] shadow-[0_0_0_5px_#0F1512,0_4px_18px_rgba(52,211,153,0.35)]">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.25" strokeLinecap="round" aria-hidden="true">
                  <path d="M12 5v14M5 12h14" />
                </svg>
              </span>
              <span className="text-[11px] font-medium leading-none">New {nav.action.label.toLowerCase()}</span>
            </Link>
          )}

          {!nav.action && <button
            type="button"
            onClick={toggleMenu}
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            aria-controls="mobile-menu"
            className={`flex flex-col items-center justify-center gap-1 min-h-[58px] px-1 py-1.5 transition-colors ${
              menuOpen ? "text-[#34D399]" : "text-[#8A9791] active:bg-[#E6EDEA]/[0.05]"
            }`}
          >
            <NavIcon href="more" className="w-[22px] h-[22px]" />
            <span className="text-[10px] font-medium leading-none">More</span>
          </button>}
        </div>
      </div>
    </nav>
  );
}
