import type { BookingRow, FacilityDay } from "./types";

/**
 * Time arithmetic for the booking sheet.
 *
 * Everything is "minutes since midnight of the business day", so a turf that
 * stays open past midnight needs no special case: 1 am is simply minute 1500 of
 * the day it belongs to. Dates stay as plain YYYY-MM-DD strings and are never
 * pushed through a timezone.
 */

const pad = (n: number) => String(n).padStart(2, "0");

/** "18:30:00" (or "6:30:00") -> 1110 */
export function toMinutes(time: string): number {
  const [h, m] = time.split(":").map(Number);
  return (h || 0) * 60 + (m || 0);
}

/** 1110 -> "18:30:00"; 1500 -> "01:00:00" (the clock time, wrapped). */
export function toTime(minutes: number): string {
  const m = ((minutes % 1440) + 1440) % 1440;
  return `${pad(Math.floor(m / 60))}:${pad(m % 60)}:00`;
}

/** 1110 -> "6:30 pm"; 720 -> "12 pm" */
export function clock(minutes: number): string {
  const m = ((minutes % 1440) + 1440) % 1440;
  const h = Math.floor(m / 60);
  const mm = m % 60;
  const hour = ((h + 11) % 12) + 1;
  return `${hour}${mm ? `:${pad(mm)}` : ""} ${h < 12 ? "am" : "pm"}`;
}

export function duration(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

export function todayString(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function shiftDate(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  const next = new Date(y, m - 1, d + days);
  return `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}`;
}

export function longDate(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}

export function shortDate(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

/** Where a booking starts on the sheet for `date`, in minutes of that day. */
export function bookingStart(b: BookingRow, date: string): number {
  if (b.starts_at) {
    const [day, time] = b.starts_at.split(/[ T]/);
    const [y, m, d] = day.split("-").map(Number);
    const [y0, m0, d0] = date.split("-").map(Number);
    const days = Math.round((Date.UTC(y, m - 1, d) - Date.UTC(y0, m0 - 1, d0)) / 86400000);
    return days * 1440 + toMinutes(time ?? "00:00:00");
  }
  return toMinutes(b.start_time);
}

/** A facility's open hours as [open, close) minutes; a close at or before the
 *  opening time means it closes after midnight. */
export function openHours(f: Pick<FacilityDay, "opens_at" | "closes_at">): [number, number] {
  const open = toMinutes(f.opens_at || "06:00:00");
  let close = toMinutes(f.closes_at || "23:00:00");
  if (close <= open) close += 1440;
  return [open, close];
}

export type SheetRow =
  | { kind: "free"; start: number; end: number }
  | { kind: "booking"; start: number; end: number; booking: BookingRow };

/**
 * One facility's day as a single column: each booking once, and the free time
 * between bookings cut into slots. A booking that starts off the grid (6:30 on
 * an hourly sheet) simply leaves a shorter free slot before it.
 */
export function buildSheet(f: FacilityDay, date: string): SheetRow[] {
  const [open, close] = openHours(f);
  const step = f.slot_minutes > 0 ? f.slot_minutes : 60;
  const live = f.bookings
    .filter((b) => b.status !== "Cancelled")
    .map((b) => ({ booking: b, start: bookingStart(b, date) }))
    .map((x) => ({ ...x, end: x.start + (x.booking.duration_mins || step) }))
    .sort((a, b) => a.start - b.start);

  const rows: SheetRow[] = [];
  // A booking taken outside today's opening hours still has to be seen.
  let cursor = Math.min(open, live[0]?.start ?? open);
  const end = Math.max(close, live[live.length - 1]?.end ?? close);
  let i = 0;

  while (cursor < end) {
    while (i < live.length && live[i].end <= cursor) i++;
    const next = live[i];
    if (next && next.start <= cursor) {
      rows.push({ kind: "booking", start: next.start, end: next.end, booking: next.booking });
      cursor = Math.max(cursor, next.end);
      i++;
      continue;
    }
    // Free until the next grid line, the next booking, or closing — whichever is first.
    const gridLine = open + (Math.floor((cursor - open) / step) + 1) * step;
    const until = Math.min(gridLine, next ? next.start : end, end);
    rows.push({ kind: "free", start: cursor, end: until });
    cursor = until;
  }
  return rows;
}
