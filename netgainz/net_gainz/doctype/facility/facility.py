# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""A Facility is anything the business rents out by the slot — a turf, a court, a
pitch, a lane, a room. It carries the two things a booking needs from it: when it is
open, and what an hour costs at each time of day.

The clock helpers live here because both the rate card (this file) and the booking
(``facility_booking``) have to agree on one rule that is easy to get subtly wrong:
**a time range whose end is at or before its start runs past midnight.** A turf that
"closes at 01:00" and an evening rate "22:00 to 02:00" both mean the small hours of
the NEXT calendar day, and both still belong to the day they started on.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt, to_timedelta

from netgainz.net_gainz.doctype.session_pack.session_pack import DEFAULT_HSN_SAC

DAY_MINUTES = 24 * 60

ALL_DAYS = "All days"
WEEKDAYS = "Weekdays"
WEEKENDS = "Weekends"
DAY_TYPES = (ALL_DAYS, WEEKDAYS, WEEKENDS)

SLOT_LENGTHS = (30, 60)
DEFAULT_SLOT_MINUTES = 60
DEFAULT_OPENS_AT = "06:00:00"
DEFAULT_CLOSES_AT = "23:00:00"


# --------------------------------------------------------------------------- #
# clock helpers (shared with facility_booking and operations.bookings)
# --------------------------------------------------------------------------- #
def minutes_of_day(value) -> int:
	"""A Time value as whole minutes past midnight.

	The database hands a Time back as a ``timedelta``; the owner app sends
	"19:00" or "19:00:00". Both land here.
	"""
	if value in (None, ""):
		frappe.throw("A time is needed.")
	try:
		seconds = int(to_timedelta(value).total_seconds())
	except Exception:
		frappe.throw(f"{value} is not a time. Use the 24-hour form, like 19:00.")
	return (seconds // 60) % DAY_MINUTES


def clock(minutes: int) -> str:
	"""Minutes past midnight -> "HH:MM:SS" (wraps past 24:00)."""
	minutes = int(minutes) % DAY_MINUTES
	return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def short_clock(minutes: int) -> str:
	"""Minutes past midnight -> "HH:MM", for messages a person reads."""
	return clock(minutes)[:5]


def band_segments(from_time, to_time) -> list[tuple[int, int]]:
	"""The minute ranges of one clock day that a from/to pair covers.

	An ordinary band is one range. A band that ends at or before it starts runs past
	midnight, so on the clock it is two: the evening, and the small hours.
	"""
	start, end = minutes_of_day(from_time), minutes_of_day(to_time)
	if end > start:
		return [(start, end)]
	segments = [(start, DAY_MINUTES)]
	if end > 0:
		segments.append((0, end))
	return segments


def stays_open_past_midnight(opens_at, closes_at) -> bool:
	return minutes_of_day(closes_at) <= minutes_of_day(opens_at)


class Facility(Document):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# Frappe fills every empty Time field of a NEW document with the time right
		# now and ignores the field's own default (model/create_new.py) — so a turf
		# saved without hours would "open" and "close" at whatever minute it was typed
		# in. Name the real defaults before that can happen; a record loaded from the
		# database already has its hours and is left alone.
		if self.get("opens_at") is None:
			self.opens_at = DEFAULT_OPENS_AT
		if self.get("closes_at") is None:
			self.closes_at = DEFAULT_CLOSES_AT

	def validate(self):
		self.facility_name = (self.facility_name or "").strip()
		if not self.facility_name:
			frappe.throw("Give it a name.")
		if flt(self.rate_per_hour) <= 0:
			frappe.throw("Set a rate per hour greater than zero.")

		self.slot_minutes = cint(self.slot_minutes) or DEFAULT_SLOT_MINUTES
		if self.slot_minutes not in SLOT_LENGTHS:
			frappe.throw("The slot length must be 30 or 60 minutes.")

		self.opens_at = self.opens_at or DEFAULT_OPENS_AT
		self.closes_at = self.closes_at or DEFAULT_CLOSES_AT
		# Parsed for their own sake: a bad time is caught here, not at the first booking.
		minutes_of_day(self.opens_at)
		minutes_of_day(self.closes_at)

		# HSN/SAC is mandatory to bill at all (india_compliance requires it on a sales
		# Item) — defaulted the way plans and packs are, so a facility can never be
		# silently unbookable.
		if not self.gst_hsn_code:
			self.gst_hsn_code = (
				frappe.db.get_single_value("Business Settings", "default_hsn_sac") or DEFAULT_HSN_SAC
			)

		self._validate_rates()

	def _validate_rates(self):
		"""Positive rates, real time ranges, and no two rates of the same day type
		claiming the same minute — the price of an hour must never depend on which
		row happens to be read first.

		An "All days" row may overlap a "Weekdays" or "Weekends" row on purpose: the
		more specific one wins, which is how "evenings cost more, and weekend evenings
		more still" is written down.
		"""
		claimed: dict[str, list[tuple[int, int, int]]] = {}
		for row in self.get("rates") or []:
			if row.day_type not in DAY_TYPES:
				frappe.throw(f"Rate {row.idx}: pick All days, Weekdays or Weekends.")
			if flt(row.rate_per_hour) <= 0:
				frappe.throw(f"Rate {row.idx}: the rate per hour must be greater than zero.")
			start, end = minutes_of_day(row.from_time), minutes_of_day(row.to_time)
			if start == end:
				frappe.throw(
					f"Rate {row.idx}: the start and end time are the same. "
					"For a price that applies all day, use the Rate per Hour instead."
				)
			for seg_start, seg_end in band_segments(row.from_time, row.to_time):
				for other_start, other_end, other_idx in claimed.get(row.day_type, []):
					if seg_start < other_end and other_start < seg_end:
						frappe.throw(
							f"Rate {row.idx} ({row.day_type}, {short_clock(start)} to {short_clock(end)}) "
							f"overlaps rate {other_idx}. Two rates for the same days cannot cover "
							"the same time."
						)
				claimed.setdefault(row.day_type, []).append((seg_start, seg_end, row.idx))
