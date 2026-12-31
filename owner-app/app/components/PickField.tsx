"use client";

// Choosing one name out of hundreds: tap the field, type a few letters, tap the name.
// The list runs down the screen, with the ones used lately first.

import { useCallback, useEffect, useState } from "react";
import { FullScreen, List, ListRow, SearchBox } from "@/app/components/kit";
import { matches } from "@/lib/orders";

export type Choice = {
  label: string;
  sub?: string;
  /** Anything else it can be found by, such as a phone number. */
  also?: string;
  photo?: string;
  /** When it was last used; empty if never. */
  last?: string | null;
};

const RECENT = 6;
const PAGE = 50;

export default function PickField({
  label,
  noun,
  value,
  choices,
  onChange,
  onAdd,
  placeholder,
  search,
  none,
  big = false,
}: {
  label: string;
  /** What is being picked: "customer", "supplier", "item". */
  noun: string;
  value: string;
  choices: Choice[];
  onChange: (label: string) => void;
  /** Opens a form for a new one, with what was typed. Without it a new name is only picked. */
  onAdd?: (typed: string) => void;
  placeholder: string;
  /** The hint in the search box. */
  search: string;
  /** Offered first, for picking nobody. */
  none?: { label: string; sub: string };
  /** For goods, picked by how they look. */
  big?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <div>
      <span className="ng-label" aria-hidden="true">
        {label}
      </span>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={`${label}: ${value || placeholder}`}
        onClick={() => setOpen(true)}
        className="ng-input flex items-center justify-between gap-3 text-left"
      >
        <span className={`truncate ${value ? "" : "text-[#9CAAA4]"}`}>{value || placeholder}</span>
        <svg className="shrink-0 text-[#9CAAA4]" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open && (
        <Picker
          noun={noun}
          // A name that is not saved yet can be corrected, not typed again.
          start={choices.some((c) => same(c.label, value)) ? "" : value}
          choices={choices}
          search={search}
          none={none}
          big={big}
          onClose={close}
          onPick={(name) => {
            onChange(name);
            close();
          }}
          onAdd={
            onAdd &&
            ((typed) => {
              close();
              onAdd(typed);
            })
          }
        />
      )}
    </div>
  );
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

function Picker({
  noun,
  start,
  choices,
  search,
  none,
  big,
  onClose,
  onPick,
  onAdd,
}: {
  noun: string;
  start: string;
  choices: Choice[];
  search: string;
  none?: { label: string; sub: string };
  big: boolean;
  onClose: () => void;
  onPick: (label: string) => void;
  onAdd?: (typed: string) => void;
}) {
  const [find, setFind] = useState(start);
  const [upTo, setUpTo] = useState(PAGE);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const typed = find.trim().replace(/\s+/g, " ");
  const begins = (c: Choice) => c.label.toLowerCase().startsWith(typed.toLowerCase());
  const hits = typed
    ? choices
        .filter((c) => matches(`${c.label} ${c.also ?? ""}`, typed))
        .sort((a, b) => Number(begins(b)) - Number(begins(a)))
    : choices;
  const recent =
    typed || choices.length <= RECENT
      ? []
      : choices
          .filter((c) => c.last)
          .sort((a, b) => (a.last! < b.last! ? 1 : -1))
          .slice(0, RECENT);
  const known = choices.some((c) => same(c.label, typed));
  // A phone number is a search, not a name to add.
  const canAdd = typed.length >= 2 && /\p{L}/u.test(typed) && !known;
  const add = onAdd ? () => onAdd(known ? "" : typed) : canAdd ? () => onPick(typed) : null;

  const row = (c: Choice) => (
    <ListRow key={c.label} mark={c.label} photo={c.photo} big={big} title={c.label} sub={c.sub} onClick={() => onPick(c.label)} />
  );
  const heading = (text: string) => <h2 className="text-sm text-[#9CAAA4] mt-5 mb-2">{text}</h2>;

  return (
    <FullScreen
      title={`Select ${noun}`}
      back="Back"
      onBack={onClose}
      footer={
        add ? (
          <button type="button" onClick={add} className="ng-btn ng-btn-secondary w-full max-w-2xl mx-auto !flex !min-h-[52px] !text-base">
            <span className="truncate">{canAdd ? `+ Add ${noun}: ${typed}` : `+ Add new ${noun}`}</span>
          </button>
        ) : (
          <p className="text-center text-[15px] text-[#9CAAA4]">To add a new {noun}, enter its name above.</p>
        )
      }
    >
      <div className="max-w-2xl mx-auto">
        <form
          className="sticky top-0 z-10 -mt-5 pt-5 pb-3 bg-[#0B100E]"
          onSubmit={(e) => {
            e.preventDefault();
            if (typed && hits.length === 1) onPick(hits[0].label);
          }}
        >
          <SearchBox
            autoFocus
            value={find}
            onChange={(v) => {
              setFind(v);
              setUpTo(PAGE);
            }}
            label={search}
          />
        </form>
        {none && !typed && (
          <List>
            <ListRow title={none.label} sub={none.sub} onClick={() => onPick("")} />
          </List>
        )}
        {recent.length > 0 && (
          <>
            {heading("Recent")}
            <List>{recent.map(row)}</List>
            {heading(`All ${noun}s (${choices.length.toLocaleString("en-IN")})`)}
          </>
        )}
        {hits.length > 0 ? (
          <div className={none && !typed && !recent.length ? "mt-3" : ""}>
            <List>
              {hits.slice(0, upTo).map(row)}
              {hits.length > upTo && (
                <button type="button" onClick={() => setUpTo(upTo + PAGE)} className="w-full px-4 min-h-[60px] text-left text-[15px] text-[#34D399]">
                  Show more ({(hits.length - upTo).toLocaleString("en-IN")})
                </button>
              )}
            </List>
          </div>
        ) : (
          <p className="py-6 text-[15px] text-[#9CAAA4]">
            {typed ? `No ${noun}s match “${typed}”.` : `No ${noun}s yet.`}
          </p>
        )}
      </div>
    </FullScreen>
  );
}
