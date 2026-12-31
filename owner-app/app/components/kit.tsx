"use client";

// The pieces these screens are made of, so they all look and behave alike.

import Link from "next/link";
import { matches } from "@/lib/orders";

export function Problem({ children }: { children: React.ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="rounded-lg bg-[#F87171]/[0.12] px-3.5 py-3 text-[15px] text-[#FCA5A5]">
      {children}
    </p>
  );
}

export function Loading() {
  return (
    <div className="flex flex-col gap-3" aria-label="Loading">
      {[96, 72, 72, 72].map((h, i) => (
        <div key={i} className="ng-card animate-pulse" style={{ height: h }} />
      ))}
    </div>
  );
}

/** A screen's name, with its one main action beside it. */
export function Title({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 min-h-[48px]">
      <h1 className="text-2xl font-medium text-[#E6EDEA] leading-tight min-w-0">{children}</h1>
      {action}
    </div>
  );
}

export function Back({ href, label }: { href: string; label: string }) {
  return (
    <Link
      href={href}
      className="inline-flex items-center gap-1.5 self-start min-h-[44px] -my-2 text-[15px] text-[#9CAAA4] hover:text-[#E6EDEA]"
    >
      <span aria-hidden="true">←</span> {label}
    </Link>
  );
}

/** A job that takes the whole screen until it is finished, with its button held at the foot. */
export function FullScreen({
  title,
  back,
  onBack,
  right,
  footer,
  children,
}: {
  title: string;
  back: string;
  onBack: () => void;
  right?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="fixed inset-0 z-[55] bg-[#0B100E] flex flex-col">
      <header className="shrink-0 pt-[env(safe-area-inset-top)] shadow-[0_1px_0_#29352F]">
        <div className="max-w-6xl mx-auto h-14 px-2 sm:px-6 flex items-center gap-1">
          <button
            type="button"
            onClick={onBack}
            aria-label={back}
            className="grid place-items-center w-12 h-12 shrink-0 text-[#C9D5CF] hover:text-[#E6EDEA]"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d={back === "Close" ? "M18 6 6 18M6 6l12 12" : "M15 5l-7 7 7 7"} />
            </svg>
          </button>
          <h1 className="text-lg font-medium text-[#E6EDEA] truncate flex-1">{title}</h1>
          {right}
        </div>
      </header>
      <div className="flex-1 overflow-y-auto overscroll-contain">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-5">{children}</div>
      </div>
      {footer && (
        <div className="shrink-0 shadow-[0_-1px_0_#29352F] bg-[#0F1512] pb-[env(safe-area-inset-bottom)]">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-3">{footer}</div>
        </div>
      )}
    </div>
  );
}

export function Segments({ items, on }: { items: { href: string; label: string }[]; on: string }) {
  return (
    <nav className="grid auto-cols-fr grid-flow-col rounded-xl bg-[#131A17] p-1 shadow-[0_0_0_1px_#29352F]">
      {items.map((i) => (
        <Link
          key={i.href}
          href={i.href}
          aria-current={i.href === on ? "page" : undefined}
          className={`grid place-items-center min-h-[44px] rounded-lg text-[15px] transition-colors ${
            i.href === on ? "bg-[#26332D] text-[#E6EDEA] font-medium" : "text-[#9CAAA4] hover:text-[#E6EDEA]"
          }`}
        >
          {i.label}
        </Link>
      ))}
    </nav>
  );
}

export const SALES = [
  { href: "/bills", label: "Invoices" },
  { href: "/orders", label: "Orders" },
  { href: "/estimates", label: "Estimates" },
  { href: "/customers", label: "Customers" },
];

const TINTS = ["#1C3A2F", "#33301A", "#1F3140", "#3A2430", "#2D2A44", "#203A3B"];

/** A square that stands for an item or a person: its photo, the end of a code, or initials. */
export function Mark({ name, size = 48, photo }: { name: string; size?: number; photo?: string }) {
  const first = name.trim().split(/\s+/)[0] ?? "";
  const coded = /\d/.test(first);
  const text = coded
    ? (first.split(/[-/]/).pop() ?? first).slice(-4)
    : name
        .split(/\s+/)
        .filter((w) => /^[\p{L}\p{N}]/u.test(w))
        .slice(0, 2)
        .map((w) => w[0].toUpperCase())
        .join("");
  const tint = TINTS[[...name].reduce((n, c) => n + c.charCodeAt(0), 0) % TINTS.length];
  return (
    <span
      aria-hidden="true"
      className="relative overflow-hidden grid place-items-center shrink-0 rounded-xl text-[#E6EDEA] font-medium"
      style={{ width: size, height: size, background: tint, fontSize: coded ? 13 : 16 }}
    >
      {text}
      {photo && (
        // eslint-disable-next-line @next/next/no-img-element -- already small, and private to this login
        <img
          key={photo}
          src={photo}
          alt=""
          loading="lazy"
          className="absolute inset-0 w-full h-full object-cover"
          onError={(e) => (e.currentTarget.style.display = "none")}
        />
      )}
    </span>
  );
}

/** One line of any list: who or what, a second line, and money on the right. */
export function ListRow({
  href,
  onClick,
  mark,
  photo,
  big = false,
  title,
  sub,
  right,
  under,
  tone = "muted",
}: {
  href?: string;
  onClick?: () => void;
  mark?: string;
  photo?: string;
  /** For goods, picked by how they look. */
  big?: boolean;
  title: React.ReactNode;
  sub?: React.ReactNode;
  right?: React.ReactNode;
  under?: React.ReactNode;
  tone?: "muted" | "due" | "good" | "late";
}) {
  const tones = { muted: "text-[#9CAAA4]", due: "text-[#FBBF24]", good: "text-[#34D399]", late: "text-[#FCA5A5]" };
  const body = (
    <>
      {mark && <Mark name={mark} size={big ? 56 : 44} photo={photo} />}
      <span className="min-w-0 flex-1 text-left">
        <span className="block text-base text-[#E6EDEA] truncate">{title}</span>
        {sub && <span className="block text-sm text-[#9CAAA4] truncate">{sub}</span>}
      </span>
      {(right || under) && (
        <span className="text-right shrink-0">
          <span className="block ng-fig text-base text-[#E6EDEA]">{right}</span>
          {under && <span className={`block text-sm ${tones[tone]}`}>{under}</span>}
        </span>
      )}
    </>
  );
  const look = "w-full flex items-center gap-3 px-4 py-3 min-h-[68px] hover:bg-[#E6EDEA]/[0.03] active:bg-[#E6EDEA]/[0.06] transition-colors";
  if (href)
    return (
      <Link href={href} className={look}>
        {body}
      </Link>
    );
  if (onClick)
    return (
      <button type="button" onClick={onClick} className={look}>
        {body}
      </button>
    );
  return <div className={look.replace(/hover:\S+ active:\S+/, "")}>{body}</div>;
}

export function List({ children }: { children: React.ReactNode }) {
  return <div className="ng-card divide-y divide-[#29352F] overflow-hidden">{children}</div>;
}

/** Rows drawn at a time; a busy month has thousands. */
export const STEP = 50;

export function More({ shown, all, onMore }: { shown: number; all: number; onMore: () => void }) {
  if (shown >= all) return null;
  return (
    <button type="button" className="ng-btn ng-btn-secondary" onClick={onMore}>
      Show more ({all - shown} left)
    </button>
  );
}

export function Empty({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section className="ng-card px-6 py-12 flex flex-col items-center text-center gap-2">
      <h2 className="text-lg text-[#E6EDEA]">{title}</h2>
      <p className="text-[15px] text-[#9CAAA4] max-w-sm">{children}</p>
      {action && <div className="mt-3">{action}</div>}
    </section>
  );
}

/** Digits and one point only: "1,000" is a thousand, never nothing. */
export function NumInput({
  value,
  onChange,
  className = "",
  ...rest
}: {
  value: string;
  onChange: (value: string) => void;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <input
      {...rest}
      className={`ng-input ng-fig ${className}`}
      inputMode="decimal"
      autoComplete="off"
      value={value}
      onChange={(e) => {
        const [whole, ...rest] = e.target.value.replace(/[^\d.]/g, "").split(".");
        onChange(rest.length ? `${whole}.${rest.join("").slice(0, 2)}` : whole);
      }}
    />
  );
}

export function SearchBox({
  value,
  onChange,
  label,
  autoFocus = false,
}: {
  value: string;
  onChange: (v: string) => void;
  label: string;
  autoFocus?: boolean;
}) {
  return (
    <div className="relative">
      <svg
        className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#9CAAA4]"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        aria-hidden="true"
      >
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.5-3.5" />
      </svg>
      <input
        className="ng-input !pl-11"
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={label}
        aria-label={label}
        autoComplete="off"
        autoFocus={autoFocus}
      />
    </div>
  );
}

/** A name with the ones already known offered underneath, one tap each. */
export function NamePick({
  label,
  value,
  onChange,
  known,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  known: string[];
  placeholder?: string;
}) {
  const typed = value.trim().toLowerCase();
  const done = known.some((k) => k.toLowerCase() === typed);
  const offer = done ? [] : known.filter((k) => matches(k, value.trim())).slice(0, 5);
  return (
    <div>
      <label>
        <span className="ng-label">{label}</span>
        <input
          className="ng-input"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          autoComplete="off"
        />
      </label>
      {offer.length > 0 && (
        <div className="flex gap-2 mt-2 overflow-x-auto ng-noscrollbar -mx-1 px-1 py-0.5">
          {offer.map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => onChange(k)}
              className="shrink-0 min-h-[44px] rounded-full px-3.5 text-sm text-[#C9D5CF] bg-[#1F2A25] hover:bg-[#26332D]"
            >
              {k}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Two or three choices side by side; none is picked until the owner picks. */
export function Choices<T extends string>({
  items,
  on,
  onPick,
  label,
}: {
  items: readonly { key: T; label: string }[];
  on: T | null;
  onPick: (key: T) => void;
  label: string;
}) {
  return (
    <div className="grid auto-cols-fr grid-flow-col gap-2" role="group" aria-label={label}>
      {items.map((i) => (
        <button
          key={i.key}
          type="button"
          aria-pressed={on === i.key}
          onClick={() => onPick(i.key)}
          className={`min-h-[48px] rounded-xl text-[15px] border transition-colors ${
            on === i.key
              ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.1] font-medium"
              : "border-[#4A5851] text-[#C9D5CF]"
          }`}
        >
          {i.label}
        </button>
      ))}
    </div>
  );
}

export function Sum({ label, value, strong, tone }: { label: string; value: string; strong?: boolean; tone?: string }) {
  return (
    <div
      className={`flex justify-between items-baseline gap-3 ${strong ? "text-lg text-[#E6EDEA] font-medium" : "text-[15px] text-[#9CAAA4]"}`}
    >
      <dt>{label}</dt>
      <dd className={`ng-fig whitespace-nowrap ${tone ?? ""}`}>{value}</dd>
    </div>
  );
}

/** Actions held at the bottom of the screen, above the menu, where the thumb is. */
export function BottomBar({ children }: { children: React.ReactNode }) {
  return (
    <>
      <div className="h-24 md:hidden" aria-hidden="true" />
      <div className="fixed inset-x-0 bottom-[calc(58px+env(safe-area-inset-bottom))] z-40 px-4 pt-3 pb-8 bg-[#0B100E] shadow-[0_-1px_0_#29352F] md:static md:bg-transparent md:shadow-none md:p-0">
        <div className="max-w-2xl mx-auto flex gap-3 [&>*]:flex-1">{children}</div>
      </div>
    </>
  );
}
