# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One rented slot at a Facility: who, when, for how much.

The record owns exactly one rule — **two live bookings at the same facility may not
overlap** — and it enforces it on every save, so a booking typed straight into the
database screens cannot double-book a slot any more than the desk can. Everything
about money lives on the Sales Invoice the booking points at; see
``operations.bookings``.

``starts_at`` / ``ends_at`` are real datetimes, derived here, and are what clashes
are tested on. They exist because the business day and the calendar day part company
at a facility that stays open past midnight: a Saturday-night slot at 00:30 is on
Saturday's sheet and Saturday's rates, but it happens on Sunday, and it must clash
with nothing on Saturday at 00:30.
"""

from datetime import timedelta

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, get_datetime, getdate

from netgainz.net_gainz.doctype.facility.facility import (
	DAY_MINUTES,
	DEFAULT_CLOSES_AT,
	DEFAULT_OPENS_AT,
	clock,
	minutes_of_day,
	short_clock,
)

BOOKED = "Booked"
CANCELLED = "Cancelled"

# A slot longer than a day is a typing mistake, not a booking.
MAX_DURATION_MINS = DAY_MINUTES


def duration_minutes(duration_mins) -> int:
	"""The booking's length as whole minutes, refused in plain words when it is not one."""
	minutes = cint(duration_mins)
	if minutes <= 0:
		frappe.throw("How long is the booking? The length must be more than zero minutes.")
	if minutes > MAX_DURATION_MINS:
		frappe.throw("A single booking cannot be longer than 24 hours.")
	return minutes


def slot_window(facility, booking_date, start_time, duration_mins):
	"""``(starts_at, ends_at)`` for a slot on business day ``booking_date``.

	``facility`` is a Facility name, or anything carrying ``opens_at`` / ``closes_at``.
	A start time in the small hours — before opening, and before a closing time that
	is itself past midnight — is the tail of the business day, so it lands on the next
	calendar date. Any other start time is on ``booking_date`` itself.
	"""
	if isinstance(facility, str):
		facility = frappe.db.get_value("Facility", facility, ["opens_at", "closes_at"], as_dict=True)
		if not facility:
			frappe.throw("That facility does not exist.")
	if not booking_date:
		frappe.throw("Which day is the booking for?")
	opens = minutes_of_day(facility.get("opens_at") or DEFAULT_OPENS_AT)
	closes = minutes_of_day(facility.get("closes_at") or DEFAULT_CLOSES_AT)
	start = minutes_of_day(start_time)

	day = getdate(booking_date)
	if closes <= opens and start < closes and start < opens:
		day = add_days(day, 1)
	starts_at = get_datetime(f"{day} {clock(start)}")
	return starts_at, starts_at + timedelta(minutes=duration_minutes(duration_mins))


def find_clash(facility, starts_at, ends_at, exclude=None, lock=False):
	"""The first live booking at ``facility`` that overlaps the window, or ``None``.

	Back-to-back slots do not clash: 19:00-20:00 and 20:00-21:00 share an instant, not
	a minute. ``lock`` makes it a locking read — it then sees bookings another desk
	committed a moment ago, whatever this transaction read earlier, which is what
	makes "check, then insert" safe.
	"""
	rows = frappe.db.sql(
		f"""
		SELECT name, customer_name, starts_at, ends_at
		FROM `tabFacility Booking`
		WHERE facility = %(facility)s
		  AND status != %(cancelled)s
		  AND starts_at < %(ends_at)s
		  AND ends_at > %(starts_at)s
		  AND name != %(exclude)s
		ORDER BY starts_at ASC
		LIMIT 1
		{"FOR UPDATE" if lock else ""}
		""",
		{
			"facility": facility,
			"cancelled": CANCELLED,
			"starts_at": get_datetime(starts_at),
			"ends_at": get_datetime(ends_at),
			"exclude": exclude or "",
		},
		as_dict=True,
	)
	return rows[0] if rows else None


def clash_message(clash, facility_name) -> str:
	start = get_datetime(clash.starts_at)
	end = get_datetime(clash.ends_at)
	return (
		f"{facility_name} is already booked from {short_clock(start.hour * 60 + start.minute)} "
		f"to {short_clock(end.hour * 60 + end.minute)} for {clash.customer_name}."
	)


# What the invoice was raised for. Once it exists these may not be edited on the
# booking: the books would go on saying one thing and the booking another.
INVOICED_FIELDS = ("facility", "member", "channel", "amount", "grand_total", "sales_invoice")


class FacilityBooking(Document):
	def validate(self):
		self.customer_name = (self.customer_name or "").strip()
		if not self.customer_name:
			frappe.throw("Who is the booking for? A name is needed.")
		if flt(self.amount) < 0:
			frappe.throw("The price cannot be less than zero.")

		self.duration_mins = duration_minutes(self.duration_mins)
		self.starts_at, self.ends_at = slot_window(
			self.facility, self.booking_date, self.start_time, self.duration_mins
		)
		# The booking's money belongs to the place it was played at.
		if not self.branch:
			self.branch = frappe.db.get_value("Facility", self.facility, "branch")

		self._guard_the_money()
		if (self.status or BOOKED) != CANCELLED:
			clash = find_clash(self.facility, self.starts_at, self.ends_at, exclude=self.name)
			if clash:
				frappe.throw(clash_message(clash, self.facility_name or self.facility))

	def _guard_the_money(self):
		"""A booking that has been invoiced changes its money only through the
		actions in ``operations.bookings``, which move the books with it. A plain
		edit — the app's generic save, an import, the database screens — may still
		correct a name, a phone number, a note or the time."""
		before = self.get_doc_before_save()
		if not before or not before.get("sales_invoice"):
			return
		for field in INVOICED_FIELDS:
			if self.has_value_changed(field):
				frappe.throw(
					"This booking has been invoiced, so its facility and price cannot be edited. "
					"Cancel it and make a new booking instead."
				)
		if self.has_value_changed("status") and not self.flags.cancelled_with_its_money:
			if self.status == CANCELLED:
				frappe.throw("Use Cancel on the booking, so its invoice is settled with it.")
			frappe.throw("A cancelled booking cannot be brought back. Make a new booking instead.")

	def on_trash(self):
		if self.sales_invoice:
			frappe.throw("This booking has an invoice in the books and cannot be deleted. Cancel it instead.")
