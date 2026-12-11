"use client";

import { useEffect } from "react";

/**
 * A form or a detail that sits over the screen you were on.
 *
 * Phone first: it rises from the bottom edge, where the thumb already is, and
 * the action row stays pinned above the home bar. From tablet up the same thing
 * is a centred dialog. Escape or a tap outside closes it.
 */
export default function Sheet({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
  error,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
  /** The action row, kept visible while the body scrolls. */
  footer?: React.ReactNode;
  /** Why the last action was refused. Shown above the action row, where the
   *  thumb and the eye already are — never at the bottom of the scrolling part. */
  error?: string | null;
}) {
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="absolute inset-0 bg-black/60" onClick={onClose} aria-hidden="true" />
      <div className="ng-sheet ng-rise relative w-full sm:max-w-[480px] max-h-[92dvh] sm:max-h-[88vh] flex flex-col rounded-t-2xl sm:rounded-xl">
        {/* The grab mark that says "this came up from below". */}
        <div
          className="sm:hidden mx-auto mt-2 w-9 h-1 rounded-full bg-[#434D49]"
          aria-hidden="true"
        />
        <div className="flex items-start justify-between gap-3 px-5 pt-3 sm:pt-5 pb-3">
          <div className="min-w-0">
            <h2 className="text-lg font-medium text-[#E6EDEA] leading-tight">{title}</h2>
            {subtitle && <p className="text-[13px] text-[#8A9791] mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mr-2 -mt-1 inline-flex items-center justify-center w-10 h-10 rounded-lg text-[#8A9791] hover:text-[#E6EDEA] hover:bg-[#E6EDEA]/[0.06] transition-colors"
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M18 6 6 18" />
              <path d="m6 6 12 12" />
            </svg>
          </button>
        </div>
        <div className="px-5 pb-5 overflow-y-auto overscroll-contain flex-1">{children}</div>
        {(footer || error) && (
          <div className="px-5 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] border-t border-[#232D28]">
            {error && (
              <p
                role="alert"
                className="mb-3 px-3 py-2.5 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]"
              >
                {error}
              </p>
            )}
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
