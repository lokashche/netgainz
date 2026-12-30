# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Facility bookings — a turf, court, pitch, lane or room rented by the slot.

A gym sells time in months; a turf sells it in hours. Everything a membership
business needed was already here, but none of it fits a customer who rings up on a
Thursday, pays 500 to hold Saturday 7 pm, and pays the rest when the game ends. This
module is that sale, and it adds no accounting of its own:

* **The booking is invoiced the moment it is made.** One submitted Sales Invoice for
  the agreed price, on the Stage 7 rails (``packs._sell``'s shape). The advance and
  the balance are ordinary Payment Entries against it, so the cash reaches Profit
  First, the dashboard, branch profit and the financial reports the same day it is
  received — through ``billing.gym_collected_paise``, with **no Profit First code
  changed**. The invoice, not the booking, is where "what is still owed" lives.
* **Paid and balance are never stored.** They are read from the invoice and its
  payments every time, for the reason a pack's burn-down is counted from its log:
  a figure that is computed cannot drift from the books.
* **A slot is exclusive.** Two live bookings at one facility may not overlap. The
  record enforces it on every save; the entry points here also lock the Facility row
  first, so two desks pressing "Book" in the same second cannot both win.
* **Cancelling is three different money events, and the books tell them apart.**
  What was never paid is credited away (no cash moves, Profit First unchanged). What
  is handed back is credited AND paid out through the refund rails, so it leaves
  Profit First. What was paid and is kept — a forfeited advance — stays exactly where
  it is, as income. Taking money is the desk's job; giving it back is the owner's,
  as everywhere else in the product.
* **The price is a quote, not a rule.** Each hour is priced from the facility's rate
  card (a Weekdays / Weekends rate beats an All days rate, which beats the base
  rate), but the desk may agree any price — turfs negotiate, the same as gyms.

Prices are before tax: for a GST-registered business the tax rides on top, exactly as
it does for plans, packs and day passes, and ``grand_total`` is what the customer
actually owes.

Walk-ins are billed to the one shared "Walk-in" Customer (who actually played is on
the booking); a regular who has a Member record is billed to their own account.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import pairwise

import frappe
from frappe.utils import add_months, cint, flt, formatdate, get_datetime, get_first_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, currency, payment_modes, period_lock, refunds

# The same module, for functions whose ``branch`` argument shadows the name above.
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting.provisioning import _company
from netgainz.net_gainz.doctype.facility.facility import (
	ALL_DAYS,
	DAY_MINUTES,
	WEEKDAYS,
	WEEKENDS,
	band_segments,
	clock,
	minutes_of_day,
	short_clock,
)
from netgainz.net_gainz.doctype.facility_booking.facility_booking import (
	BOOKED,
	CANCELLED,
	clash_message,
	duration_minutes,
	find_clash,
	slot_window,
)
from netgainz.net_gainz.operations import packs
from netgainz.net_gainz.profit_first import calc

SOURCES = ("Walk-in", "Phone", "WhatsApp", "Online App", "Regular", "Other")
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Half a paisa: money comparisons tolerate float dust, never a real paisa.
EPSILON = 0.005


# --------------------------------------------------------------------------- #
# provisioning (silent — ERPNext is an engine, not a UI)
# --------------------------------------------------------------------------- #
def provision_facility(facility) -> str | None:
	"""Ensure the Facility has its sellable service Item; returns the Item name.

	One Item per facility, so ERPNext's own item-wise sales already answer "which
	turf earns" without a line of reporting code.
	"""
	if isinstance(facility, str):
		facility = frappe.get_doc("Facility", facility)
	if facility.get("item") and frappe.db.exists("Item", facility.item):
		return facility.item
	item = packs._ensure_item(
		facility.name, facility.facility_name, facility.gst_hsn_code, facility.get("description")
	)
	if item:
		facility.db_set("item", item, update_modified=False)
	return item


def on_facility_update(doc, method=None):
	"""``on_update`` doc_event for Facility. Idempotent, best-effort."""
	if frappe.flags.in_install:
		return
	try:
		provision_facility(doc)
	except Exception:
		frappe.log_error(title="Facility provisioning failed")


# --------------------------------------------------------------------------- #
# the price of a slot (pure — no database, so the paise can be tested alone)
# --------------------------------------------------------------------------- #
def is_weekend(booking_date) -> bool:
	"""Saturday and Sunday. Decided by the BUSINESS day: a Saturday-night slot that
	runs past midnight is weekend-priced to its last minute."""
	return getdate(booking_date).weekday() >= 5


def price_slot(base_rate, bands, weekend: bool, start_min: int, duration_mins: int):
	"""Price ``duration_mins`` starting at ``start_min`` (minutes past midnight).

	``bands`` is a list of ``(day_type, from_min, to_min, rate_per_hour)`` clock
	ranges (see ``facility.band_segments``). Each minute takes the rate of the
	Weekdays / Weekends band covering it, else the All days band, else ``base_rate``.

	Returns ``(total_paise, breakdown)``. Every stretch at one rate is rounded to
	whole paise once and the total is the sum of those, so the breakdown always adds
	up to the price to the paisa.
	"""
	wanted = WEEKENDS if weekend else WEEKDAYS
	specific = [b for b in bands if b[0] == wanted]
	general = [b for b in bands if b[0] == ALL_DAYS]
	end_min = start_min + duration_mins

	# Every clock time at which the rate could change, on each day the slot touches.
	cuts = {start_min, end_min}
	for _day_type, band_from, band_to, _rate in specific + general:
		for day in range(end_min // DAY_MINUTES + 1):
			for edge in (band_from, band_to):
				point = day * DAY_MINUTES + edge
				if start_min < point < end_min:
					cuts.add(point)
	for day in range(1, end_min // DAY_MINUTES + 1):
		if start_min < day * DAY_MINUTES < end_min:
			cuts.add(day * DAY_MINUTES)
	points = sorted(cuts)

	def rate_at(minute):
		tod = minute % DAY_MINUTES
		for group in (specific, general):
			for _day_type, band_from, band_to, rate in group:
				if band_from <= tod < band_to:
					return flt(rate)
		return flt(base_rate)

	stretches: list[list] = []
	for piece_from, piece_to in pairwise(points):
		rate = rate_at(piece_from)
		if stretches and stretches[-1][2] == rate:
			stretches[-1][1] = piece_to
		else:
			stretches.append([piece_from, piece_to, rate])

	total_paise = 0
	breakdown = []
	for piece_from, piece_to, rate in stretches:
		minutes = piece_to - piece_from
		paise = calc.round_half_away(calc.to_paise(rate) * minutes / 60.0)
		total_paise += paise
		breakdown.append(
			{
				"from": clock(piece_from),
				"to": clock(piece_to),
				"minutes": minutes,
				"rate_per_hour": flt(rate),
				"amount": calc.to_rupees(paise),
			}
		)
	return total_paise, breakdown


# --------------------------------------------------------------------------- #
# small readers
# --------------------------------------------------------------------------- #
def _facility(name, for_update=False):
	"""The Facility document. ``for_update`` locks its row until the transaction ends
	— the queue two desks stand in when they book the same turf at once."""
	if not name or not frappe.db.exists("Facility", name):
		frappe.throw("That facility does not exist.")
	return frappe.get_doc("Facility", name, for_update=for_update)


def _bands(facility) -> list[tuple]:
	return [
		(row.day_type, seg_from, seg_to, flt(row.rate_per_hour))
		for row in facility.get("rates") or []
		for seg_from, seg_to in band_segments(row.from_time, row.to_time)
	]


def _price(facility, booking_date, start_time, duration):
	"""``(paise, breakdown, starts_at, ends_at)`` for a slot at ``facility``."""
	starts_at, ends_at = slot_window(facility, booking_date, start_time, duration)
	paise, breakdown = price_slot(
		facility.rate_per_hour,
		_bands(facility),
		is_weekend(booking_date),
		minutes_of_day(start_time),
		duration,
	)
	return paise, breakdown, starts_at, ends_at


def _total(si) -> float:
	"""What an invoice asks the customer for — the rounded total where the business
	rounds, since that is the figure ERPNext counts outstanding against."""
	return flt(si.get("rounded_total")) or flt(si.get("grand_total"))


def prices_include_tax() -> bool:
	"""Is a booking price the figure the customer pays, GST and all?

	On by default: a turf quotes "1,200 an hour" and means 1,200 handed over. Read
	straight from the stored value because a Single hands back 0, not the field's
	default, for a setting nobody has saved yet — and "never touched" must mean the
	default here, not its opposite.
	"""
	stored = frappe.db.sql(
		"SELECT value FROM `tabSingles` WHERE doctype = %s AND field = %s",
		("Business Settings", "booking_prices_include_tax"),
	)
	return bool(cint(stored[0][0])) if stored and stored[0][0] is not None else True


def _money(invoices) -> dict[str, dict]:
	"""``{invoice: {"paid", "outstanding", "net_total"}}``, read from the books.

	``paid`` is cash received net of cash handed back: every submitted Payment Entry
	allocation against the invoice **or against a credit note raised on it**. A refund
	is a ``Pay`` entry whose allocation ERPNext writes negative (traced in
	``accounting.refunds``), so the sum nets it out with no special case.
	"""
	invoices = [i for i in set(invoices or []) if i]
	if not invoices:
		return {}
	money = {
		row.name: {
			"paid": 0.0,
			"outstanding": flt(row.outstanding_amount),
			"net_total": flt(row.net_total),
		}
		for row in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", invoices]},
			fields=["name", "outstanding_amount", "net_total"],
			limit_page_length=0,
		)
	}
	owner_of = {name: name for name in money}
	for note in frappe.get_all(
		"Sales Invoice",
		filters={"return_against": ["in", list(money)], "docstatus": 1},
		fields=["name", "return_against"],
		limit_page_length=0,
	):
		owner_of[note.name] = note.return_against
	if not owner_of:
		return money
	for row in frappe.db.sql(
		"""
		SELECT per.reference_name AS invoice, SUM(per.allocated_amount) AS allocated
		FROM `tabPayment Entry Reference` per
		INNER JOIN `tabPayment Entry` pe ON pe.name = per.parent
		WHERE pe.docstatus = 1
		  AND per.reference_doctype = 'Sales Invoice'
		  AND per.reference_name IN %(names)s
		GROUP BY per.reference_name
		""",
		{"names": tuple(owner_of)},
		as_dict=True,
	):
		money[owner_of[row.invoice]]["paid"] += flt(row.allocated)
	return money


def _state(booking, money) -> tuple[float, float]:
	"""``(paid, balance)`` of one booking. A cancelled booking owes nothing: its
	unpaid part was credited away when it was cancelled."""
	figures = money.get(booking.get("sales_invoice")) or {"paid": 0.0, "outstanding": 0.0}
	paid = max(0.0, flt(figures["paid"], 2))
	if booking.get("status") == CANCELLED:
		return paid, 0.0
	return paid, max(0.0, flt(figures["outstanding"], 2))


def _net(booking, money) -> float:
	"""The booking's value before GST — the invoice's own net total."""
	figures = money.get(booking.get("sales_invoice"))
	return flt(figures["net_total"], 2) if figures else flt(booking.get("amount"))


def _tax(booking, money) -> float:
	"""The GST inside what the customer owes (0 for a business that charges none)."""
	if not money.get(booking.get("sales_invoice")):
		return 0.0
	return max(0.0, flt(flt(booking.get("grand_total")) - _net(booking, money), 2))


BOOKING_FIELDS = [
	"name",
	"facility",
	"facility_name",
	"branch",
	"booking_date",
	"start_time",
	"duration_mins",
	"starts_at",
	"ends_at",
	"customer_name",
	"phone",
	"member",
	"amount",
	"grand_total",
	"status",
	"source",
	"channel",
	"sales_invoice",
	"notes",
	"cancelled_on",
	"cancel_reason",
	"refund_amount",
]


def _row(booking, money) -> dict:
	"""One booking as the owner app reads it."""
	paid, balance = _state(booking, money)
	ends_at = get_datetime(booking.ends_at)
	return {
		"name": booking.name,
		"facility": booking.facility,
		"facility_name": booking.facility_name or booking.facility,
		"branch": booking.branch,
		"booking_date": str(booking.booking_date),
		"start_time": clock(minutes_of_day(booking.start_time)),
		"end_time": clock(ends_at.hour * 60 + ends_at.minute),
		"starts_at": str(booking.starts_at),
		"ends_at": str(booking.ends_at),
		"duration_mins": cint(booking.duration_mins),
		"customer_name": booking.customer_name,
		"phone": booking.phone,
		"member": booking.member,
		"amount": flt(booking.amount),
		"grand_total": flt(booking.grand_total),
		"tax": _tax(booking, money),
		"paid": paid,
		"balance": balance,
		"status": booking.status,
		"source": booking.source,
		"channel": booking.channel,
		"notes": booking.notes,
		"sales_invoice": booking.sales_invoice,
		"cancelled_on": str(booking.cancelled_on) if booking.cancelled_on else None,
		"cancel_reason": booking.cancel_reason,
		"refund_amount": flt(booking.refund_amount),
	}


def _booking(name):
	if not name or not frappe.db.exists("Facility Booking", name):
		frappe.throw("That booking does not exist.")
	branch_mod.assert_can_see("Facility Booking", name)
	return frappe.get_doc("Facility Booking", name)


def _booking_row(name) -> dict:
	booking = frappe.db.get_value("Facility Booking", name, BOOKING_FIELDS, as_dict=True)
	return _row(booking, _money([booking.sales_invoice]))


def _payment_mode(payment_mode) -> str:
	mode = (payment_mode or "Cash").strip()
	if mode not in payment_modes.PAYMENT_MODES and not frappe.db.exists("Mode of Payment", mode):
		frappe.throw(f"{mode} is not an accepted payment mode. Use Cash, UPI, Card or Bank Transfer.")
	return mode


def _company_or_throw() -> str:
	company = _company()
	if not company:
		frappe.throw("Your business is not set up yet. Contact your administrator.")
	return company


# --------------------------------------------------------------------------- #
# the money (Sales Invoice + Payment Entries, on the Stage 7 rails)
# --------------------------------------------------------------------------- #
def _invoice_doc(customer, item, rate, description, cost_center, due_date, remarks, company, tax_inclusive):
	"""The booking's Sales Invoice, built but not saved.

	``packs._sell``'s shape (traced there): resolve the party's tax template and
	EXPAND its rows — without ``set_taxes`` the invoice comes out with
	``taxes_and_charges`` set but no GST charged. Split from the saving so a quote
	can read the tax off the very document a booking would post.

	``tax_inclusive`` marks every tax row "included in the rate" — the loader's move
	for history invoices (``history_books.post_row``): the price typed is the price
	paid, and ERPNext works the GST out from inside it, to the paisa.
	"""
	posting_date = getdate(today())
	si = frappe.new_doc("Sales Invoice")
	si.customer = customer
	si.company = company
	si.set_posting_time = 1
	si.posting_date = posting_date
	# Owed when the game is played — or now, for a booking written up afterwards.
	si.due_date = max(getdate(due_date or posting_date), posting_date)
	si.cost_center = cost_center
	si.remarks = remarks
	si.append("items", {"item_code": item, "qty": 1, "rate": flt(rate), "cost_center": cost_center})
	si.set_missing_values(for_validate=True)
	currency.pin_to_company_currency(si, company)
	if si.taxes_and_charges and not si.get("taxes"):
		si.set_taxes()
	if tax_inclusive:
		# The price typed is the price paid — to the paisa, so not rounded to the
		# rupee either (a half-hour at 1,125 an hour is 562.50, and stays 562.50).
		si.disable_rounded_total = 1
		for tax in si.get("taxes") or []:
			# A flat "Actual" charge cannot sit inside a rate; ERPNext refuses it.
			if tax.charge_type != "Actual":
				tax.included_in_print_rate = 1
	# After set_missing_values, which would otherwise put the Item's own text back.
	for row in si.items:
		row.description = description
	return si


def _receive(sales_invoice, amount, payment_mode, cost_center, company) -> str:
	"""Take ``amount`` against the booking's invoice as a submitted Payment Entry."""
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	posting_date = getdate(today())
	with billing._as_engine():
		pe = get_payment_entry("Sales Invoice", sales_invoice)
	pe.payment_type = "Receive"
	pe.posting_date = posting_date
	pe.reference_date = posting_date
	pe.mode_of_payment = payment_mode
	paid_to = payment_modes.paid_to_account(company, payment_mode)
	if paid_to:
		pe.paid_to = paid_to
	pe.paid_amount = amount
	pe.received_amount = amount
	pe.cost_center = cost_center
	# ERPNext refuses money into a Bank-type account without a reference number, and
	# the desk has none to type for a UPI scan. Same fallback as billing.record_payment:
	# the invoice being paid — traceable, and what the statement reconciles against.
	paid_into_bank = frappe.db.get_value("Account", pe.get("paid_to"), "account_type") == "Bank"
	pe.reference_no = sales_invoice if paid_into_bank else pe.get("reference_no")
	billing._allocate_oldest_first(pe, sales_invoice, amount)
	pe.insert(ignore_permissions=True)
	pe.submit()
	return pe.name


def _slot_label(facility_name, booking_date, starts_at, ends_at) -> str:
	return (
		f"{facility_name}, {formatdate(booking_date)} "
		f"{short_clock(starts_at.hour * 60 + starts_at.minute)}"
		f"-{short_clock(ends_at.hour * 60 + ends_at.minute)}"
	)


def _tax_estimate(facility, amount, tax_inclusive) -> dict:
	"""What a slot at ``amount`` comes to, and how much of it is tax — read off the
	same unsaved invoice a booking would post, so the desk quotes the figure the
	customer will actually be asked for. Best-effort: a business that cannot bill yet
	still gets its price."""
	try:
		company = _company()
		item = provision_facility(facility)
		if not company or not item or flt(amount) <= 0:
			return {"tax": None, "grand_total": flt(amount)}
		si = _invoice_doc(
			customer=packs._ensure_walkin_customer(company),
			item=item,
			rate=amount,
			description=facility.facility_name,
			cost_center=branch.branch_cost_center(facility.branch, company),
			due_date=None,
			remarks=None,
			company=company,
			tax_inclusive=tax_inclusive,
		)
		si.calculate_taxes_and_totals()
		total = _total(si)
		return {"tax": flt(total - flt(si.net_total), 2), "grand_total": flt(total, 2)}
	except Exception:
		return {"tax": None, "grand_total": flt(amount)}


# --------------------------------------------------------------------------- #
# quoting and reading
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def quote(facility, booking_date, start_time, duration_mins) -> dict:
	"""What a slot costs, hour by hour, and whether it is free.

	``amount`` is the rate-card price and ``grand_total`` what the customer would owe.
	They are the same figure when booking prices already include GST
	(``includes_tax``) or the business charges none; otherwise the GST rides on top."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	branch_mod.assert_can_see("Facility", facility)

	fac = _facility(facility)
	duration = duration_minutes(duration_mins)
	paise, breakdown, starts_at, ends_at = _price(fac, booking_date, start_time, duration)
	amount = calc.to_rupees(paise)
	clash = find_clash(fac.name, starts_at, ends_at)
	includes_tax = prices_include_tax()
	return {
		"facility": fac.name,
		"booking_date": str(getdate(booking_date)),
		"start_time": clock(minutes_of_day(start_time)),
		"end_time": clock(ends_at.hour * 60 + ends_at.minute),
		"starts_at": str(starts_at),
		"ends_at": str(ends_at),
		"duration_mins": duration,
		"hours": flt(duration / 60.0, 2),
		"weekend": is_weekend(booking_date),
		"amount": amount,
		"breakdown": breakdown,
		"clash": bool(clash),
		"clash_with": clash.name if clash else None,
		"clash_message": clash_message(clash, fac.facility_name) if clash else None,
		"is_active": cint(fac.is_active),
		"includes_tax": includes_tax,
		**_tax_estimate(fac, amount, includes_tax),
	}


def _facility_card(fac) -> dict:
	return {
		"name": fac.name,
		"facility_name": fac.facility_name,
		"kind": fac.kind,
		"branch": fac.branch,
		"is_active": cint(fac.is_active),
		"slot_minutes": cint(fac.slot_minutes) or 60,
		"opens_at": clock(minutes_of_day(fac.opens_at or "06:00:00")),
		"closes_at": clock(minutes_of_day(fac.closes_at or "23:00:00")),
		"rate_per_hour": flt(fac.rate_per_hour),
	}


FACILITY_FIELDS = [
	"name",
	"facility_name",
	"kind",
	"branch",
	"is_active",
	"slot_minutes",
	"opens_at",
	"closes_at",
	"rate_per_hour",
]


@frappe.whitelist()
def list_facilities(branch=None, include_inactive=0) -> dict:
	"""Every facility in the branch scope with its rate card — the setup screen and
	the booking form read this in one call."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	filters = {} if cint(include_inactive) else {"is_active": 1}
	rows = frappe.get_all(
		"Facility",
		filters=branch_mod.filter_by_branch(filters, branch_mod.scope(branch)),
		fields=[*FACILITY_FIELDS, "gst_hsn_code", "description"],
		order_by="is_active desc, facility_name asc",
		limit_page_length=0,
	)
	rates: dict[str, list] = {}
	if rows:
		for rate in frappe.get_all(
			"Facility Rate",
			filters={"parent": ["in", [r.name for r in rows]], "parenttype": "Facility"},
			fields=["parent", "day_type", "from_time", "to_time", "rate_per_hour"],
			order_by="parent asc, idx asc",
			limit_page_length=0,
		):
			rates.setdefault(rate.parent, []).append(
				{
					"day_type": rate.day_type,
					"from_time": clock(minutes_of_day(rate.from_time)),
					"to_time": clock(minutes_of_day(rate.to_time)),
					"rate_per_hour": flt(rate.rate_per_hour),
				}
			)
	facilities = [
		{
			**_facility_card(r),
			"gst_hsn_code": r.gst_hsn_code,
			"description": r.description,
			"rates": rates.get(r.name, []),
		}
		for r in rows
	]
	return {"facilities": facilities, "count": len(facilities)}


@frappe.whitelist()
def day_view(booking_date=None, branch=None) -> dict:
	"""One business day at every facility — the booking sheet.

	Cancelled bookings are listed (the desk needs to see that the 7 pm was called
	off) but count for nothing in the totals except ``cancelled`` and ``forfeited``.
	``branch`` narrows it to one location."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	day = getdate(booking_date or today())
	branches = branch_mod.scope(branch)
	bookings = frappe.get_all(
		"Facility Booking",
		filters=branch_mod.filter_by_branch({"booking_date": day}, branches),
		fields=BOOKING_FIELDS,
		order_by="starts_at asc",
		limit_page_length=0,
	)
	# Active facilities, plus any switched off since that still has this day's games.
	names = set(
		frappe.get_all(
			"Facility",
			filters=branch_mod.filter_by_branch({"is_active": 1}, branches),
			pluck="name",
			limit_page_length=0,
		)
	) | {b.facility for b in bookings}
	facilities = (
		frappe.get_all(
			"Facility",
			filters={"name": ["in", list(names)]},
			fields=FACILITY_FIELDS,
			order_by="facility_name asc",
			limit_page_length=0,
		)
		if names
		else []
	)

	money = _money([b.sales_invoice for b in bookings])
	by_facility: dict[str, list] = {}
	totals = {
		"bookings": 0,
		"hours": 0.0,
		"value": 0.0,
		"collected": 0.0,
		"balance": 0.0,
		"cancelled": 0,
		"forfeited": 0.0,
	}
	for booking in bookings:
		row = _row(booking, money)
		by_facility.setdefault(booking.facility, []).append(row)
		if row["status"] == CANCELLED:
			totals["cancelled"] += 1
			totals["forfeited"] += row["paid"]
			continue
		totals["bookings"] += 1
		totals["hours"] += row["duration_mins"] / 60.0
		totals["value"] += row["grand_total"]
		totals["collected"] += row["paid"]
		totals["balance"] += row["balance"]

	return {
		"date": str(day),
		"weekend": is_weekend(day),
		"facilities": [{**_facility_card(f), "bookings": by_facility.get(f.name, [])} for f in facilities],
		"totals": {k: (flt(v, 2) if isinstance(v, float) else v) for k, v in totals.items()},
	}


@frappe.whitelist()
def get_booking(booking) -> dict:
	"""One booking with its live paid / balance — the detail sheet."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	_booking(booking)
	return _booking_row(booking)


# --------------------------------------------------------------------------- #
# booking a slot
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
def create_booking(
	facility,
	booking_date,
	start_time,
	duration_mins,
	customer_name,
	phone=None,
	amount=None,
	advance=0,
	payment_mode="Cash",
	member=None,
	source="Walk-in",
	notes=None,
	channel=None,
	customer=None,
) -> dict:
	"""Book a slot: the invoice, the advance and the booking, in one action.

	``amount`` is the agreed price; left blank it is the rate-card quote. Whether that
	price already includes GST is the business's setting (:func:`prices_include_tax`).
	``advance`` is whatever is paid now (0 to the full total). Nothing is left behind
	when any step is refused — a booking with no invoice, or an invoice with no
	booking, cannot exist.

	``channel`` names a booking app the slot came through. The advance is then money
	the APP is holding, not money in the till: it is posted with the app's own mode of
	payment, into its "held" ledger, and ``payment_mode`` is ignored. Whatever is still
	owed is collected at the gate like any other balance.

	``customer`` is a saved customer the booking is billed to. A name only typed goes on
	the shared walk-in, as before."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	branch_mod.assert_can_see("Facility", facility)

	company = _company_or_throw()
	currency.assert_paise_safe(company)
	period_lock.assert_postable(getdate(today()), company)

	# Locked first: from here to the end of the request, nobody else books this facility.
	fac = _facility(facility, for_update=True)
	if not cint(fac.is_active):
		frappe.throw(f"{fac.facility_name} is switched off and is not taking bookings.")

	duration = duration_minutes(duration_mins)
	customer_name = (customer_name or "").strip()
	bill_to = None
	if customer and not member:
		saved = packs.saved_customer(customer)
		bill_to, member = saved.name, saved.member
		customer_name = customer_name or saved.customer_name
	if member:
		if not frappe.db.exists("Member", member):
			frappe.throw(f"Member {member} does not exist.")
		branch_mod.assert_can_see("Member", member)
		member_name, bill_to = frappe.db.get_value("Member", member, ["full_name", "customer"])
		customer_name = customer_name or member_name
		if not bill_to:
			frappe.throw(
				f"{member_name} cannot be billed yet. Open and save the member once, then try again."
			)
	if not customer_name:
		frappe.throw("Who is the booking for? A name is needed.")
	source = source or "Walk-in"
	if channel:
		app = frappe.db.get_value(
			"Booking Channel", channel, ["name", "is_active", "mode_of_payment"], as_dict=True
		)
		if not app:
			frappe.throw(f"There is no booking app called {channel}.")
		if not cint(app.is_active):
			frappe.throw(f"{app.name} is switched off. Switch it back on, or book without it.")
		channel, source = app.name, "Online App"
		payment_mode = app.mode_of_payment or app.name
	if source not in SOURCES:
		frappe.throw(f"{source} is not one of: {', '.join(SOURCES)}.")
	payment_mode = _payment_mode(payment_mode)
	advance = flt(advance)
	if advance < 0:
		frappe.throw("The advance cannot be less than zero.")

	paise, _breakdown, starts_at, ends_at = _price(fac, booking_date, start_time, duration)
	clash = find_clash(fac.name, starts_at, ends_at, lock=True)
	if clash:
		frappe.throw(clash_message(clash, fac.facility_name))

	price = flt(amount) if amount not in (None, "") else calc.to_rupees(paise)
	if price <= 0:
		frappe.throw("The price must be greater than zero.")

	item = provision_facility(fac)
	if not item:
		frappe.throw(f"{fac.facility_name} cannot bill yet (no tax code). Set one on it, or in Settings.")
	cost_center = branch.branch_cost_center(fac.branch, company)
	label = _slot_label(fac.facility_name, booking_date, starts_at, ends_at)

	save_point = "facility_booking"
	frappe.db.savepoint(save_point)
	try:
		si = _invoice_doc(
			customer=bill_to or packs._ensure_walkin_customer(company),
			item=item,
			rate=price,
			description=f"{label} ({customer_name})",
			cost_center=cost_center,
			due_date=booking_date,
			remarks=f"NetGainz: booking, {label}, for {customer_name}",
			company=company,
			tax_inclusive=prices_include_tax(),
		)
		si.insert(ignore_permissions=True)
		si.submit()
		grand_total = _total(si)
		if advance > grand_total + EPSILON:
			frappe.throw(
				f"The advance ({advance:,.2f}) is more than the booking comes to ({grand_total:,.2f})."
			)

		payment_entry = None
		if advance > 0:
			payment_entry = _receive(si.name, advance, payment_mode, cost_center, company)

		booking = frappe.get_doc(
			{
				"doctype": "Facility Booking",
				"facility": fac.name,
				"branch": fac.branch,
				"booking_date": getdate(booking_date),
				"start_time": clock(minutes_of_day(start_time)),
				"duration_mins": duration,
				"customer_name": customer_name,
				"phone": phone,
				"member": member,
				"source": source,
				"channel": channel,
				# The price as agreed. With GST inside it this IS the total; with GST
				# on top it is the figure before tax. The invoice holds the split.
				"amount": price,
				"grand_total": grand_total,
				"sales_invoice": si.name,
				"status": BOOKED,
				"notes": notes,
			}
		)
		booking.insert()
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise

	money = _money([si.name])
	paid, balance = _state(booking, money)
	return {
		"booking": booking.name,
		"facility": fac.name,
		"starts_at": str(booking.starts_at),
		"ends_at": str(booking.ends_at),
		"amount": flt(booking.amount),
		"grand_total": grand_total,
		"tax": _tax(booking, money),
		"paid": paid,
		"balance": balance,
		"channel": channel,
		"sales_invoice": si.name,
		"payment_entry": payment_entry,
	}


@frappe.whitelist(methods=["POST"])
def collect_payment(booking, amount=None, payment_mode="Cash") -> dict:
	"""Take money against a booking — the balance at the end of the game, or part of
	it. Never more than is owed."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	doc = _booking(booking)
	if doc.status == CANCELLED:
		frappe.throw("This booking was cancelled. There is nothing to collect on it.")
	if not doc.sales_invoice:
		frappe.throw("This booking has no invoice to collect against.")

	company = _company_or_throw()
	currency.assert_paise_safe(company)
	period_lock.assert_postable(getdate(today()), company)
	payment_mode = _payment_mode(payment_mode)

	_paid, balance = _state(doc, _money([doc.sales_invoice]))
	if balance <= EPSILON:
		frappe.throw("This booking is already paid in full.")
	amount = flt(amount) if amount not in (None, "") else balance
	if amount <= 0:
		frappe.throw("The amount must be greater than zero.")
	if amount > balance + EPSILON:
		frappe.throw(f"Only {balance:,.2f} is left to pay on this booking.")

	payment_entry = _receive(
		doc.sales_invoice, amount, payment_mode, branch.branch_cost_center(doc.branch, company), company
	)
	paid, balance = _state(doc, _money([doc.sales_invoice]))
	return {"booking": doc.name, "paid": paid, "balance": balance, "payment_entry": payment_entry}


# --------------------------------------------------------------------------- #
# changing a booking
# --------------------------------------------------------------------------- #
def _net_off(sales_invoice, credit_note, company) -> float:
	"""Net whatever a credit note still holds against what its invoice still shows.

	ERPNext lets a credit note stand on its own — a negative balance, money owed BACK
	— whenever it is worth more than the invoice has outstanding. After a cancellation
	that leaves two open documents for one settled matter: the invoice still "owing"
	its unpaid part and the credit note "owed" the same amount. ERPNext's own Payment
	Reconciliation is what an accountant would use to close the pair, so that is what
	is used here: it posts one Journal Entry inside the customer's account (traced
	2026-12-11: invoice 590 / credit note -590 -> both 0). No cash moves and no
	Payment Entry is touched, so Profit First does not change.

	Returns the amount netted (0 when the credit was already netted natively).
	"""
	owed_back = -flt(frappe.db.get_value("Sales Invoice", credit_note, "outstanding_amount"))
	still_showing = flt(frappe.db.get_value("Sales Invoice", sales_invoice, "outstanding_amount"))
	amount = min(owed_back, still_showing)
	if amount <= EPSILON:
		return 0.0

	invoice = frappe.db.get_value("Sales Invoice", sales_invoice, ["customer", "debit_to"], as_dict=True)
	# As the engine: the reconciliation submits its Journal Entry with a plain
	# ``submit()`` and offers no ignore-permissions escape, while gym roles hold READ
	# ONLY on ERPNext doctypes. Same reasoning, and same helper, as the native
	# Subscription machinery in billing.py — the role was checked at the entry point.
	with billing._as_engine():
		pr = frappe.new_doc("Payment Reconciliation")
		pr.company = company
		pr.party_type = "Customer"
		pr.party = invoice.customer
		pr.receivable_payable_account = invoice.debit_to
		# Walk-ins share one Customer, who may have hundreds of open bookings: ask for
		# exactly this pair rather than the first fifty of everything.
		pr.invoice_name = sales_invoice
		pr.payment_name = credit_note
		pr.get_unreconciled_entries()
		payments = [p.as_dict() for p in pr.payments if p.reference_name == credit_note]
		invoices = [i.as_dict() for i in pr.invoices if i.invoice_number == sales_invoice]
		if not payments or not invoices:
			return 0.0
		pr.allocate_entries(frappe._dict({"invoices": invoices, "payments": payments}))
		pr.reconcile()
	return amount


@frappe.whitelist(methods=["POST"])
def cancel_booking(booking, refund_amount=0, reason=None, payment_mode=None) -> dict:
	"""Call a booking off and free the slot.

	* What was never paid is credited away — no cash moves.
	* ``refund_amount`` (anything from nothing to all that was paid) is credited AND
	  paid back, so it leaves Profit First. Owner only.
	* Whatever was paid and is not refunded is kept, and stays income.

	ONE credit note, for the unpaid part plus the refund. It cannot be two: an invoice
	line can be returned only once (ERPNext counts the quantity, and a partial credit
	is ``qty -1`` at a smaller rate — see ``accounting.refunds``), so a second credit
	against the same booking is refused. The refund is then paid out of that note, and
	anything it still holds is netted against the invoice (:func:`_net_off`), so every
	document ends at zero: nobody owes, nobody is owed.
	"""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	doc = _booking(booking)
	if doc.status == CANCELLED:
		frappe.throw("This booking is already cancelled.")

	refund = flt(refund_amount)
	if refund < 0:
		frappe.throw("The refund cannot be less than zero.")
	if refund > 0:
		# Staff take money; only the owner gives it back (the WP-8 rule).
		permissions.require_role(permissions.GYM_OWNER)

	paid, unpaid = _state(doc, _money([doc.sales_invoice]))
	if refund > paid + EPSILON:
		frappe.throw(f"Only {paid:,.2f} has been paid on this booking, so that is the most that can go back.")
	mode = _payment_mode(payment_mode) if refund > 0 else None

	credit_note = None
	refund_payment = None
	warnings: list[str] = []
	messages_before = len(frappe.local.message_log)
	save_point = "facility_booking_cancel"
	frappe.db.savepoint(save_point)
	try:
		credit = flt(unpaid + refund, 2)
		if doc.sales_invoice and credit > EPSILON:
			company = _company_or_throw()
			credit_note = refunds.create_credit_note(
				doc.sales_invoice,
				credit,
				f"Booking cancelled: {reason}" if reason else "Booking cancelled",
				company=company,
			)
			if refund > 0:
				payable, owed = refunds._refundable_document(doc.sales_invoice, credit_note)
				if not payable:
					frappe.throw("The books show nothing owed back on this booking, so no refund was paid.")
				refund = min(refund, owed)
				refund_payment = refunds.pay_refund(payable, refund, mode, company=company)
				warnings = refunds._sweep_warnings(today())
			_net_off(doc.sales_invoice, credit_note, company)

		doc.status = CANCELLED
		doc.cancelled_on = today()
		doc.cancel_reason = reason
		doc.refund_amount = refund
		# The record refuses a bare status edit; this one has settled the invoice.
		doc.flags.cancelled_with_its_money = True
		doc.save()
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	# ERPNext narrates what it just did ("Updating the outstanding to this invoice",
	# "Successfully Reconciled"), with links into screens the owner never opens. The
	# cancellation succeeded; those are the engine talking to itself.
	del frappe.local.message_log[messages_before:]

	return {
		"booking": doc.name,
		"status": doc.status,
		"refunded": flt(refund, 2),
		"kept": flt(max(0.0, paid - refund), 2),
		"credit_note": credit_note,
		"refund_payment": refund_payment,
		"warnings": warnings,
	}


@frappe.whitelist(methods=["POST"])
def reschedule_booking(booking, booking_date, start_time, duration_mins=None) -> dict:
	"""Move a booking to another time at the same facility. The clash rule applies;
	the price and the money already taken do not change."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	doc = _booking(booking)
	if doc.status == CANCELLED:
		frappe.throw("A cancelled booking cannot be moved. Make a new booking instead.")

	fac = _facility(doc.facility, for_update=True)
	duration = duration_minutes(duration_mins if duration_mins not in (None, "") else doc.duration_mins)
	starts_at, ends_at = slot_window(fac, booking_date, start_time, duration)
	clash = find_clash(fac.name, starts_at, ends_at, exclude=doc.name, lock=True)
	if clash:
		frappe.throw(clash_message(clash, fac.facility_name))

	doc.booking_date = getdate(booking_date)
	doc.start_time = clock(minutes_of_day(start_time))
	doc.duration_mins = duration
	doc.save()
	return _booking_row(doc.name)


# --------------------------------------------------------------------------- #
# what is owed, and how the facilities are doing
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def outstanding_bookings(branch=None) -> dict:
	"""Live bookings with money still to come, oldest first — the turf's own "money
	to collect". ``days_overdue`` counts from the day of the game."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	bookings = frappe.get_all(
		"Facility Booking",
		filters=branch_mod.filter_by_branch(
			{"status": BOOKED, "sales_invoice": ["is", "set"]}, branch_mod.scope(branch)
		),
		fields=BOOKING_FIELDS,
		order_by="starts_at asc",
		limit_page_length=0,
	)
	money = _money([b.sales_invoice for b in bookings])
	day = getdate(today())
	rows = []
	for booking in bookings:
		paid, balance = _state(booking, money)
		if balance <= EPSILON:
			continue
		rows.append(
			{
				"name": booking.name,
				"facility": booking.facility,
				"facility_name": booking.facility_name or booking.facility,
				"booking_date": str(booking.booking_date),
				"start_time": clock(minutes_of_day(booking.start_time)),
				"customer_name": booking.customer_name,
				"phone": booking.phone,
				"grand_total": flt(booking.grand_total),
				"tax": _tax(booking, money),
				"paid": paid,
				"balance": balance,
				"channel": booking.channel,
				"days_overdue": max(0, (day - getdate(booking.booking_date)).days),
			}
		)
	return {"rows": rows, "count": len(rows), "total": flt(sum(r["balance"] for r in rows), 2)}


@frappe.whitelist()
def get_booking_report(months=3, branch=None) -> dict:
	"""How the facilities did over the last ``months`` months, up to today: per
	facility, per weekday, and per hour of the clock.

	``value`` is what customers were asked for (tax included) and ``collected`` the
	cash received on those bookings, so value less collected is what is still owed.
	Cancelled bookings add nothing to value or hours; money kept on them shows as
	``forfeited``. ``by_hour`` spreads each booking over the clock hours it actually
	occupied — the honest picture of when the turf is busy."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	until = getdate(today())
	since = add_months(get_first_day(until), -(max(1, min(cint(months) or 3, 36)) - 1))
	bookings = frappe.get_all(
		"Facility Booking",
		filters=branch_mod.filter_by_branch(
			[["booking_date", "between", [since, until]]], branch_mod.scope(branch)
		),
		fields=BOOKING_FIELDS,
		order_by="starts_at asc",
		limit_page_length=0,
	)
	money = _money([b.sales_invoice for b in bookings])

	def blank():
		return {
			"bookings": 0,
			"hours": 0.0,
			"value": 0.0,
			"value_ex_tax": 0.0,
			"collected": 0.0,
			"balance": 0.0,
			"cancelled": 0,
			"forfeited": 0.0,
		}

	totals = blank()
	facilities: dict[str, dict] = {}
	weekdays = [{"weekday": name, "bookings": 0, "hours": 0.0, "value": 0.0} for name in WEEKDAY_NAMES]
	hours = {h: {"hour": h, "bookings": 0, "hours": 0.0} for h in range(24)}

	for booking in bookings:
		paid, balance = _state(booking, money)
		row = facilities.setdefault(
			booking.facility,
			{
				"facility": booking.facility,
				"facility_name": booking.facility_name or booking.facility,
				**blank(),
			},
		)
		if booking.status == CANCELLED:
			for bucket in (row, totals):
				bucket["cancelled"] += 1
				bucket["forfeited"] += paid
			continue

		length = cint(booking.duration_mins) / 60.0
		for bucket in (row, totals):
			bucket["bookings"] += 1
			bucket["hours"] += length
			bucket["value"] += flt(booking.grand_total)
			bucket["value_ex_tax"] += _net(booking, money)
			bucket["collected"] += paid
			bucket["balance"] += balance

		weekday = weekdays[getdate(booking.booking_date).weekday()]
		weekday["bookings"] += 1
		weekday["hours"] += length
		weekday["value"] += flt(booking.grand_total)

		# Walk the booking one clock hour at a time.
		cursor, end = get_datetime(booking.starts_at), get_datetime(booking.ends_at)
		while cursor < end:
			next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
			step_end = min(next_hour, end)
			hours[cursor.hour]["bookings"] += 1
			hours[cursor.hour]["hours"] += (step_end - cursor).total_seconds() / 3600.0
			cursor = step_end

	def tidy(bucket):
		return {k: (flt(v, 2) if isinstance(v, float) else v) for k, v in bucket.items()}

	return {
		"since": str(since),
		"until": str(until),
		"facilities": sorted((tidy(r) for r in facilities.values()), key=lambda r: -r["value"]),
		"by_weekday": [tidy(w) for w in weekdays],
		"by_hour": [tidy(h) for h in hours.values() if h["bookings"]],
		"totals": tidy(totals),
	}
