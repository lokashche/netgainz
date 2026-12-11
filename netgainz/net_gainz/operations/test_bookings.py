# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Turf T-1: facility bookings — a slot rented by the hour.

Pinned:

* the price of a slot is the rate card applied minute by minute — a Weekdays /
  Weekends rate beats an All days rate, which beats the base rate — and the
  breakdown always adds up to the price to the paisa, across midnight included;
* a slot is exclusive: an overlap is refused (by the action AND by the record),
  back-to-back slots are fine, and a cancelled slot can be booked again;
* a booking is REAL money the moment it is made — one submitted Sales Invoice at the
  facility's branch, the advance a Payment Entry against it — and paid / balance are
  read from that invoice, never stored;
* the balance can be collected in parts but never over-collected;
* cancelling tells three money events apart: the unpaid part is credited away with
  no cash moving, a refund leaves the cash read, and whatever is kept stays income;
* the desk books, collects and cancels; only the owner hands money back; a login
  with no gym role can do none of it; a branch manager sees only their own turf;
* Profit First and the dashboard count booking cash on the day it arrives, ex-GST;
  coach commissions never do.

Runs on the India company with india_compliance, so invoices may carry GST. Money
assertions are therefore written against the invoice's own total, in fractions that
come out exact with or without tax.
"""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, get_datetime, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.doctype.facility.facility import ALL_DAYS, WEEKDAYS, WEEKENDS, band_segments
from netgainz.net_gainz.operations import bookings, packs
from netgainz.net_gainz.profit_first import accounts as pf_accounts
from netgainz.net_gainz.profit_first import calc

PREFIX = "BKT"
OTHER_BRANCH = "BKT Second Ground"
STAFF_USER = "bk-frontdesk@example.com"
OWNER_USER = "bk-owner@example.com"
MANAGER_USER = "bk-ground-manager@example.com"
VISITOR_USER = "bk-visitor@example.com"

MONDAY, WEDNESDAY, SATURDAY = 0, 2, 5


def _coming(weekday, weeks_ahead=2):
	"""A date with the given weekday, a couple of weeks out — far enough that it is
	always in the future, so the booking's invoice falls due on the day of the game."""
	day = add_days(getdate(today()), 7 * weeks_ahead)
	return add_days(day, (weekday - day.weekday()) % 7)


def _purge():
	"""Test facilities are created fresh for every test; anything an earlier run left
	behind is cleared so branch-wide figures only ever contain this test's bookings."""
	names = frappe.get_all("Facility", filters={"name": ["like", f"{PREFIX} %"]}, pluck="name")
	if names:
		frappe.db.delete("Facility Booking", {"facility": ["in", names]})
		frappe.db.delete("Facility Rate", {"parent": ["in", names]})
		frappe.db.delete("Facility", {"name": ["in", names]})


# --------------------------------------------------------------------------- #
# the price of a slot — pure maths, no database
# --------------------------------------------------------------------------- #
class TestSlotPricing(unittest.TestCase):
	EVENING = (ALL_DAYS, 18 * 60, 23 * 60, 1200.0)
	WEEKEND_DAY = (WEEKENDS, 6 * 60, 18 * 60, 1000.0)
	WEEKEND_EVENING = (WEEKENDS, 18 * 60, 23 * 60, 1500.0)

	def _paise(self, breakdown):
		return sum(calc.to_paise(row["amount"]) for row in breakdown)

	def test_an_uncovered_hour_costs_the_base_rate(self):
		total, breakdown = bookings.price_slot(800.0, [], False, 10 * 60, 90)
		self.assertEqual(total, 120000)
		self.assertEqual(len(breakdown), 1)
		self.assertEqual(
			(breakdown[0]["from"], breakdown[0]["to"], breakdown[0]["minutes"]), ("10:00:00", "11:30:00", 90)
		)

	def test_a_slot_across_two_rates_is_priced_part_by_part(self):
		total, breakdown = bookings.price_slot(800.0, [self.EVENING], False, 17 * 60, 120)
		self.assertEqual(total, 200000, "one hour at 800 and one at 1,200")
		self.assertEqual([row["rate_per_hour"] for row in breakdown], [800.0, 1200.0])
		self.assertEqual([row["amount"] for row in breakdown], [800.0, 1200.0])
		self.assertEqual((breakdown[0]["to"], breakdown[1]["from"]), ("18:00:00", "18:00:00"))

	def test_a_weekend_rate_beats_an_all_days_rate_which_beats_the_base(self):
		bands = [self.EVENING, self.WEEKEND_DAY, self.WEEKEND_EVENING]
		weekday_morning, _ = bookings.price_slot(800.0, bands, False, 10 * 60, 60)
		weekend_morning, _ = bookings.price_slot(800.0, bands, True, 10 * 60, 60)
		weekday_evening, _ = bookings.price_slot(800.0, bands, False, 19 * 60, 60)
		weekend_evening, _ = bookings.price_slot(800.0, bands, True, 19 * 60, 60)
		self.assertEqual(
			(weekday_morning, weekend_morning, weekday_evening, weekend_evening),
			(80000, 100000, 120000, 150000),
		)

	def test_a_weekday_rate_is_ignored_at_the_weekend(self):
		bands = [(WEEKDAYS, 6 * 60, 12 * 60, 500.0)]
		self.assertEqual(bookings.price_slot(800.0, bands, False, 8 * 60, 60)[0], 50000)
		self.assertEqual(bookings.price_slot(800.0, bands, True, 8 * 60, 60)[0], 80000)

	def test_a_rate_that_runs_past_midnight_prices_a_slot_that_does_too(self):
		# 22:00 -> 02:00, the way facility.band_segments splits it on the clock.
		bands = [(ALL_DAYS, start, end, 1500.0) for start, end in band_segments("22:00:00", "02:00:00")]
		self.assertEqual(len(bands), 2)

		total, breakdown = bookings.price_slot(800.0, bands, True, 23 * 60, 120)
		self.assertEqual(total, 300000, "two hours at the night rate, either side of midnight")
		self.assertEqual(len(breakdown), 1, "one rate, so one stretch — midnight is not a price change")
		self.assertEqual((breakdown[0]["from"], breakdown[0]["to"]), ("23:00:00", "01:00:00"))

		# Starting before the night rate and running out the far side of it.
		total, breakdown = bookings.price_slot(800.0, bands, False, 21 * 60, 6 * 60)
		self.assertEqual([row["minutes"] for row in breakdown], [60, 240, 60])
		self.assertEqual(total, 80000 + 600000 + 80000)

	def test_no_paisa_is_lost_or_invented(self):
		total, breakdown = bookings.price_slot(1000.0, [], False, 9 * 60, 20)
		self.assertEqual(total, 33333, "a third of 1,000 is 333.33, not 333.3333")
		self.assertEqual(breakdown[0]["amount"], 333.33)

		bands = [(ALL_DAYS, 10 * 60, 11 * 60, 999.99), (WEEKENDS, 11 * 60, 12 * 60, 1234.56)]
		for weekend in (False, True):
			for start in (9 * 60 + 7, 10 * 60 + 41, 11 * 60 + 13):
				for minutes in (17, 60, 95, 173):
					total, breakdown = bookings.price_slot(777.77, bands, weekend, start, minutes)
					self.assertEqual(self._paise(breakdown), total)
					self.assertEqual(sum(row["minutes"] for row in breakdown), minutes)


# --------------------------------------------------------------------------- #
# facilities, bookings and their money
# --------------------------------------------------------------------------- #
class TestBookings(FrappeTestCase):
	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		self.company = pf_accounts.default_company()
		self.home = branch.ensure_default_branch(self.company)
		# This class pins the "GST on top of the price" mode; the mode a business
		# starts in (GST inside the price) has its own class below.
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 0)
		_purge()
		for email, role in (
			(STAFF_USER, permissions.GYM_STAFF),
			(OWNER_USER, permissions.GYM_OWNER),
			(MANAGER_USER, permissions.GYM_STAFF),
			(VISITOR_USER, None),
		):
			self._user(email, role)

	def tearDown(self):
		frappe.set_user("Administrator")

	# ---- helpers --------------------------------------------------------- #
	def _user(self, email, role):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": email.split("@")[0],
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		if role:
			user = frappe.get_doc("User", email)
			if role not in [r.role for r in user.roles]:
				user.append("roles", {"role": role})
				user.save(ignore_permissions=True)

	def _turf(self, rate=1000.0, rates=None, **fields):
		return frappe.get_doc(
			{
				"doctype": "Facility",
				"facility_name": f"{PREFIX} Turf {frappe.generate_hash(length=6)}",
				"rate_per_hour": rate,
				"rates": rates or [],
				**fields,
			}
		).insert(ignore_permissions=True)

	def _other_branch(self):
		if not frappe.db.exists("Business Branch", OTHER_BRANCH):
			branch.create_branch(OTHER_BRANCH)
		return OTHER_BRANCH

	def _limit_manager_to(self, branch_name):
		frappe.db.delete("User Permission", {"user": MANAGER_USER})
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": MANAGER_USER,
				"allow": "Business Branch",
				"for_value": branch_name,
			}
		).insert(ignore_permissions=True)

	def _book(self, turf, day=None, start="19:00", minutes=60, name="BKT Player", **kwargs):
		return bookings.create_booking(turf.name, day or _coming(WEDNESDAY), start, minutes, name, **kwargs)

	def _outstanding(self, invoice):
		return flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"))

	def _cash(self, start=None, end=None):
		return billing.gym_collected_paise(start or today(), end or today())

	def _status(self, booking):
		return frappe.db.get_value("Facility Booking", booking, "status")

	# ---- the facility ---------------------------------------------------- #
	def test_a_facility_defaults_its_tax_code_and_gets_a_sellable_item(self):
		turf = self._turf()
		turf.reload()
		self.assertTrue(turf.gst_hsn_code, "the tax code is defaulted — a turf can never be unbookable")
		self.assertTrue(turf.item)
		self.assertEqual(frappe.db.get_value("Item", turf.item, "gst_hsn_code"), turf.gst_hsn_code)
		self.assertEqual(turf.branch, self.home, "a facility with no branch lands at the default one")
		self.assertEqual(
			(turf.slot_minutes, str(turf.opens_at), str(turf.closes_at)), (60, "6:00:00", "23:00:00")
		)

	def test_a_facility_needs_a_rate_and_a_sane_slot_length(self):
		with self.assertRaises(frappe.ValidationError):
			self._turf(rate=0)
		with self.assertRaises(frappe.ValidationError):
			self._turf(slot_minutes=45)

	def test_rates_for_the_same_days_may_not_overlap(self):
		evening = {
			"day_type": ALL_DAYS,
			"from_time": "18:00:00",
			"to_time": "23:00:00",
			"rate_per_hour": 1200,
		}
		with self.assertRaises(frappe.ValidationError):
			self._turf(rates=[evening, {**evening, "from_time": "22:00:00", "to_time": "02:00:00"}])
		with self.assertRaises(frappe.ValidationError):
			self._turf(rates=[{**evening, "rate_per_hour": 0}])
		with self.assertRaises(frappe.ValidationError):
			self._turf(rates=[{**evening, "to_time": "18:00:00"}])
		# An All days rate and a Weekends rate over the same hours is how "weekend
		# evenings cost more still" is written — allowed, and the weekend one wins.
		turf = self._turf(rates=[evening, {**evening, "day_type": WEEKENDS, "rate_per_hour": 1500}])
		self.assertEqual(bookings.quote(turf.name, _coming(SATURDAY), "19:00", 60)["amount"], 1500.0)
		self.assertEqual(bookings.quote(turf.name, _coming(MONDAY), "19:00", 60)["amount"], 1200.0)

	# ---- quoting --------------------------------------------------------- #
	def test_a_quote_prices_each_rate_band_and_tells_weekdays_from_weekends(self):
		turf = self._turf(
			rate=800.0,
			rates=[
				{"day_type": ALL_DAYS, "from_time": "18:00:00", "to_time": "23:00:00", "rate_per_hour": 1200},
				{"day_type": WEEKENDS, "from_time": "06:00:00", "to_time": "18:00:00", "rate_per_hour": 1000},
			],
		)
		weekday = bookings.quote(turf.name, _coming(MONDAY), "17:00", 120)
		self.assertEqual(weekday["amount"], 2000.0)
		self.assertEqual(weekday["hours"], 2.0)
		self.assertFalse(weekday["weekend"])
		self.assertEqual([row["amount"] for row in weekday["breakdown"]], [800.0, 1200.0])
		self.assertEqual((weekday["start_time"], weekday["end_time"]), ("17:00:00", "19:00:00"))
		self.assertFalse(weekday["clash"])
		self.assertIsNone(weekday["clash_with"])
		self.assertFalse(weekday["includes_tax"])
		self.assertGreaterEqual(weekday["grand_total"], weekday["amount"], "any tax rides on top")
		self.assertEqual(weekday["tax"], flt(weekday["grand_total"] - weekday["amount"], 2))

		weekend = bookings.quote(turf.name, _coming(SATURDAY), "17:00", 120)
		self.assertTrue(weekend["weekend"])
		self.assertEqual(weekend["amount"], 2200.0, "the weekend day rate, then the evening rate")

	def test_a_late_slot_belongs_to_the_day_it_started_on(self):
		"""A turf open 06:00 to 02:00: Saturday's sheet runs into Sunday morning."""
		late = self._turf(
			rate=800.0,
			opens_at="06:00:00",
			closes_at="02:00:00",
			rates=[
				{"day_type": WEEKENDS, "from_time": "22:00:00", "to_time": "02:00:00", "rate_per_hour": 1500}
			],
		)
		saturday = _coming(SATURDAY)
		sunday = add_days(saturday, 1)

		across = bookings.quote(late.name, saturday, "23:00", 120)
		self.assertEqual(across["amount"], 3000.0)
		self.assertEqual(across["starts_at"], f"{saturday} 23:00:00")
		self.assertEqual(across["ends_at"], f"{sunday} 01:00:00")
		self.assertEqual(across["end_time"], "01:00:00")

		small_hours = bookings.quote(late.name, saturday, "00:30", 60)
		self.assertEqual(small_hours["starts_at"], f"{sunday} 00:30:00", "Saturday's 00:30 is on Sunday")
		self.assertTrue(small_hours["weekend"])
		self.assertEqual(small_hours["amount"], 1500.0, "still Saturday night's rate")

		# ...so the two are the same stretch of real time, and cannot both be booked.
		self._book(late, saturday, "23:00", 120)
		self.assertTrue(bookings.quote(late.name, saturday, "00:30", 60)["clash"])
		with self.assertRaises(frappe.ValidationError):
			self._book(late, saturday, "00:30", 60)
		# The next business day's 23:00 is a different night altogether.
		self.assertFalse(bookings.quote(late.name, sunday, "23:00", 120)["clash"])

		# A turf that shuts at 23:00 has no small hours: 00:30 is that calendar morning.
		early = self._turf()
		self.assertEqual(
			bookings.quote(early.name, saturday, "00:30", 60)["starts_at"], f"{saturday} 00:30:00"
		)

	# ---- booking --------------------------------------------------------- #
	def test_a_booking_is_invoiced_at_once_and_the_advance_is_real_money(self):
		turf = self._turf(rate=1000.0)
		day = _coming(WEDNESDAY)
		quoted = bookings.quote(turf.name, day, "19:00", 60)
		half = quoted["grand_total"] / 2

		result = self._book(turf, day, phone="+91 90000 00021", advance=half, payment_mode="UPI")

		si = frappe.get_doc("Sales Invoice", result["sales_invoice"])
		self.assertEqual(si.docstatus, 1)
		self.assertEqual(flt(si.net_total), 1000.0)
		self.assertEqual(result["grand_total"], quoted["grand_total"], "the quote was the real figure")
		self.assertEqual(str(si.posting_date), today(), "invoiced the day it is booked")
		self.assertEqual(getdate(si.due_date), day, "owed on the day of the game")
		self.assertEqual(si.cost_center, branch.branch_cost_center(turf.branch, self.company))
		self.assertEqual(si.items[0].item_code, frappe.db.get_value("Facility", turf.name, "item"))
		self.assertIn(turf.facility_name, si.items[0].description)
		self.assertIn("BKT Player", si.items[0].description)
		if si.taxes_and_charges:
			self.assertTrue(si.get("taxes"), "GST rows expanded, not just named")
		self.assertEqual(
			frappe.db.get_value("Customer", si.customer, "customer_name"), packs.WALKIN_CUSTOMER_NAME
		)

		pe = frappe.get_doc("Payment Entry", result["payment_entry"])
		self.assertEqual((pe.docstatus, pe.payment_type, pe.mode_of_payment), (1, "Receive", "UPI"))
		self.assertEqual(flt(pe.paid_amount), half)
		self.assertEqual(str(pe.posting_date), today())

		self.assertEqual(result["paid"], half)
		self.assertEqual(result["balance"], flt(result["grand_total"] - half, 2))
		self.assertEqual(self._outstanding(si.name), result["balance"])

		booking = frappe.get_doc("Facility Booking", result["booking"])
		self.assertEqual((booking.status, booking.source), ("Booked", "Walk-in"))
		self.assertEqual(booking.branch, turf.branch)
		self.assertEqual(get_datetime(booking.starts_at), get_datetime(f"{day} 19:00:00"))
		self.assertEqual(get_datetime(booking.ends_at), get_datetime(f"{day} 20:00:00"))
		self.assertEqual(flt(booking.amount), 1000.0)

	def test_the_desk_may_agree_a_different_price(self):
		turf = self._turf(rate=1000.0)
		result = self._book(turf, amount=850.0)
		self.assertEqual(result["amount"], 850.0)
		self.assertEqual(
			flt(frappe.db.get_value("Sales Invoice", result["sales_invoice"], "net_total")), 850.0
		)
		self.assertIsNone(result["payment_entry"], "no advance, no payment")
		self.assertEqual(result["balance"], result["grand_total"])

	def test_a_regular_is_billed_to_their_own_account(self):
		turf = self._turf()
		member = fx.make_member(f"BKT Regular {frappe.generate_hash(length=5)}")
		result = bookings.create_booking(
			turf.name, _coming(WEDNESDAY), "07:00", 60, "", member=member.name, source="Regular"
		)
		customer = frappe.db.get_value("Sales Invoice", result["sales_invoice"], "customer")
		self.assertEqual(customer, frappe.db.get_value("Member", member.name, "customer"))
		booking = frappe.get_doc("Facility Booking", result["booking"])
		self.assertEqual(booking.customer_name, member.full_name, "the name is taken from the member")
		self.assertEqual(booking.branch, turf.branch, "the turf's branch, whoever rents it")

	def test_a_booking_written_up_afterwards_is_invoiced_and_due_today(self):
		turf = self._turf()
		yesterday = add_days(getdate(today()), -1)
		result = self._book(turf, yesterday, "18:00")
		si = frappe.db.get_value(
			"Sales Invoice", result["sales_invoice"], ["posting_date", "due_date"], as_dict=True
		)
		self.assertEqual((str(si.posting_date), str(si.due_date)), (today(), today()))
		row = next(r for r in bookings.outstanding_bookings()["rows"] if r["name"] == result["booking"])
		self.assertEqual(row["days_overdue"], 1)
		self.assertEqual(row["balance"], result["grand_total"])

	def test_a_refused_booking_leaves_nothing_behind(self):
		turf = self._turf(rate=1000.0)
		item = frappe.db.get_value("Facility", turf.name, "item")
		day = _coming(WEDNESDAY)

		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, minutes=0)
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, name="  ")
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, advance=-1)
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, source="Carrier Pigeon")
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, payment_mode="Barter")
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, amount=0)
		with self.assertRaises(frappe.ValidationError):
			bookings.create_booking("BKT No Such Turf", day, "19:00", 60, "BKT Player")
		# Caught only once the invoice has been raised: more advance than the total.
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day, advance=1000000)

		self.assertEqual(frappe.db.count("Facility Booking", {"facility": turf.name}), 0)
		self.assertEqual(frappe.db.count("Sales Invoice Item", {"item_code": item}), 0)
		self.assertFalse(bookings.quote(turf.name, day, "19:00", 60)["clash"], "and the slot is still free")

		turf.db_set("is_active", 0)
		with self.assertRaises(frappe.ValidationError):
			self._book(turf, day)

	# ---- one slot, one booking ------------------------------------------- #
	def test_an_overlap_is_refused_but_back_to_back_slots_are_fine(self):
		turf = self._turf()
		day = _coming(WEDNESDAY)
		first = self._book(turf, day, "19:00", 60, name="BKT First")

		clash = bookings.quote(turf.name, day, "19:30", 60)
		self.assertTrue(clash["clash"])
		self.assertEqual(clash["clash_with"], first["booking"])
		self.assertIn("BKT First", clash["clash_message"])

		for start, minutes in (("19:30", 60), ("18:30", 60), ("19:00", 60), ("18:00", 180), ("19:15", 30)):
			with self.assertRaises(frappe.ValidationError, msg=f"{start} for {minutes} min"):
				self._book(turf, day, start, minutes)

		before = self._book(turf, day, "18:00", 60)
		after = self._book(turf, day, "20:00", 60)
		self.assertTrue(before["booking"] and after["booking"])
		# The same hour on another day, and on another turf, is nobody's business.
		self.assertTrue(self._book(turf, add_days(day, 1), "19:00", 60)["booking"])
		self.assertTrue(self._book(self._turf(), day, "19:00", 60)["booking"])

	def test_the_record_itself_refuses_a_double_booking(self):
		"""Not only the desk's action: a booking typed straight in cannot overlap."""
		turf = self._turf()
		day = _coming(WEDNESDAY)
		self._book(turf, day, "19:00", 60)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Facility Booking",
					"facility": turf.name,
					"booking_date": day,
					"start_time": "19:30:00",
					"duration_mins": 60,
					"customer_name": "BKT Back Door",
				}
			).insert(ignore_permissions=True)

	def test_a_cancelled_slot_can_be_booked_again(self):
		turf = self._turf()
		day = _coming(WEDNESDAY)
		first = self._book(turf, day, "19:00", 60)
		bookings.cancel_booking(first["booking"], reason="Rain")
		self.assertFalse(bookings.quote(turf.name, day, "19:00", 60)["clash"])
		second = self._book(turf, day, "19:00", 60, name="BKT Second")
		self.assertEqual(self._status(second["booking"]), "Booked")

	def test_moving_a_booking_respects_the_same_rule_and_touches_no_money(self):
		turf = self._turf()
		day = _coming(WEDNESDAY)
		first = self._book(turf, day, "18:00", 60, advance=100)
		self._book(turf, day, "19:00", 60)

		with self.assertRaises(frappe.ValidationError):
			bookings.reschedule_booking(first["booking"], day, "19:30")
		# Moving within its own current hour is not a clash with itself.
		nudged = bookings.reschedule_booking(first["booking"], day, "17:30")
		self.assertEqual((nudged["start_time"], nudged["end_time"]), ("17:30:00", "18:30:00"))

		moved = bookings.reschedule_booking(first["booking"], add_days(day, 1), "20:00", 90)
		self.assertEqual(moved["booking_date"], str(add_days(day, 1)))
		self.assertEqual(
			(moved["start_time"], moved["end_time"], moved["duration_mins"]), ("20:00:00", "21:30:00", 90)
		)
		self.assertEqual(moved["sales_invoice"], first["sales_invoice"])
		self.assertEqual((moved["grand_total"], moved["paid"]), (first["grand_total"], 100.0))
		self.assertTrue(self._book(turf, day, "18:00", 60)["booking"], "the old slot is free again")

		bookings.cancel_booking(first["booking"])
		with self.assertRaises(frappe.ValidationError):
			bookings.reschedule_booking(first["booking"], day, "21:00")

	def test_an_invoiced_booking_changes_its_money_only_through_its_actions(self):
		"""The app has a generic save, and there are imports and database screens. None
		of them may leave a booking saying one thing and its invoice another."""
		turf, elsewhere = self._turf(), self._turf()
		result = self._book(turf, advance=100)

		# A name, a phone number, a note: corrected freely.
		booking = frappe.get_doc("Facility Booking", result["booking"])
		booking.customer_name = "BKT Corrected Name"
		booking.notes = "Wants the floodlights on"
		booking.save()
		self.assertEqual(bookings.get_booking(result["booking"])["customer_name"], "BKT Corrected Name")

		for field, value in (("amount", 1.0), ("facility", elsewhere.name), ("status", "Cancelled")):
			edited = frappe.get_doc("Facility Booking", result["booking"])
			edited.set(field, value)
			with self.assertRaises(frappe.ValidationError, msg=field):
				edited.save()
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Facility Booking", result["booking"])
		self.assertEqual(self._status(result["booking"]), "Booked")

		bookings.cancel_booking(result["booking"])
		revived = frappe.get_doc("Facility Booking", result["booking"])
		revived.status = "Booked"
		with self.assertRaises(frappe.ValidationError):
			revived.save()

	# ---- collecting ------------------------------------------------------ #
	def test_the_balance_is_collected_in_parts_but_never_over_collected(self):
		turf = self._turf(rate=1000.0)
		result = self._book(turf)
		total = result["grand_total"]

		part = bookings.collect_payment(result["booking"], amount=300, payment_mode="Cash")
		self.assertEqual((part["paid"], part["balance"]), (300.0, flt(total - 300, 2)))

		with self.assertRaises(frappe.ValidationError):
			bookings.collect_payment(result["booking"], amount=total)
		with self.assertRaises(frappe.ValidationError):
			bookings.collect_payment(result["booking"], amount=0)

		rest = bookings.collect_payment(result["booking"])
		self.assertEqual((rest["paid"], rest["balance"]), (total, 0.0))
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)
		self.assertEqual(
			flt(frappe.db.get_value("Payment Entry", rest["payment_entry"], "paid_amount")),
			flt(total - 300, 2),
		)

		with self.assertRaises(frappe.ValidationError):
			bookings.collect_payment(result["booking"])

	# ---- cancelling ------------------------------------------------------ #
	def test_cancelling_an_unpaid_booking_moves_no_cash(self):
		turf = self._turf(rate=1000.0)
		before = self._cash()
		result = self._book(turf)

		cancelled = bookings.cancel_booking(result["booking"], reason="Team dropped out")

		self.assertEqual(
			(cancelled["status"], cancelled["refunded"], cancelled["kept"]), ("Cancelled", 0.0, 0.0)
		)
		self.assertTrue(cancelled["credit_note"], "the charge is credited away")
		self.assertIsNone(cancelled["refund_payment"])
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0, "nobody owes anything")
		self.assertEqual(self._cash(), before, "no cash moved, so Profit First is unchanged")

		booking = frappe.get_doc("Facility Booking", result["booking"])
		self.assertEqual((booking.status, str(booking.cancelled_on)), ("Cancelled", today()))
		self.assertEqual(booking.cancel_reason, "Team dropped out")
		with self.assertRaises(frappe.ValidationError):
			bookings.cancel_booking(result["booking"])
		with self.assertRaises(frappe.ValidationError):
			bookings.collect_payment(result["booking"])

	def test_a_forfeited_advance_stays_income(self):
		turf = self._turf(rate=1000.0)
		before = self._cash()
		quoted = bookings.quote(turf.name, _coming(WEDNESDAY), "19:00", 60)
		half = quoted["grand_total"] / 2
		result = self._book(turf, advance=half)
		self.assertEqual(self._cash() - before, 50000, "half of 1,000, ex-GST")

		cancelled = bookings.cancel_booking(result["booking"], reason="No show")

		self.assertEqual((cancelled["refunded"], cancelled["kept"]), (0.0, half))
		self.assertIsNone(cancelled["refund_payment"])
		# The unpaid half was credited away, and neither document is left open.
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)
		self.assertEqual(self._outstanding(cancelled["credit_note"]), 0.0)
		self.assertEqual(self._cash() - before, 50000, "the advance was kept, and is still income")
		row = bookings.get_booking(result["booking"])
		self.assertEqual((row["status"], row["paid"], row["balance"]), ("Cancelled", half, 0.0))

	def test_a_partial_refund_leaves_the_cash_read_and_the_rest_is_kept(self):
		turf = self._turf(rate=1000.0)
		before = self._cash()
		quoted = bookings.quote(turf.name, _coming(WEDNESDAY), "19:00", 60)
		total = quoted["grand_total"]
		half, fifth = total / 2, total / 5
		result = self._book(turf, advance=half)

		frappe.set_user(OWNER_USER)
		messages = len(frappe.local.message_log)
		cancelled = bookings.cancel_booking(
			result["booking"], refund_amount=fifth, reason="Ground waterlogged", payment_mode="Cash"
		)
		self.assertEqual(
			len(frappe.local.message_log), messages, "the owner is not shown the engine's own notices"
		)
		frappe.set_user("Administrator")

		self.assertEqual(cancelled["refunded"], fifth)
		self.assertEqual(cancelled["kept"], flt(half - fifth, 2))
		# One credit note for the unpaid half plus the refund: a line is returned once.
		note_total = abs(flt(frappe.db.get_value("Sales Invoice", cancelled["credit_note"], "grand_total")))
		self.assertEqual(note_total, flt(half + fifth, 2))
		refund = frappe.get_doc("Payment Entry", cancelled["refund_payment"])
		self.assertEqual((refund.docstatus, refund.payment_type), (1, "Pay"))
		self.assertEqual(flt(refund.paid_amount), fifth)
		# Every document closes at zero: nothing owed either way.
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)
		self.assertEqual(self._outstanding(cancelled["credit_note"]), 0.0)
		# 500 came in, 200 went back: 300 of real revenue stays (all ex-GST).
		self.assertEqual(self._cash() - before, 30000)

		row = bookings.get_booking(result["booking"])
		self.assertEqual(
			(row["paid"], row["balance"], row["refund_amount"]), (flt(half - fifth, 2), 0.0, fifth)
		)

	def test_a_full_refund_takes_the_booking_back_out_of_the_cash_read(self):
		turf = self._turf(rate=1000.0)
		before = self._cash()
		result = self._book(
			turf, advance=bookings.quote(turf.name, _coming(WEDNESDAY), "19:00", 60)["grand_total"]
		)
		total = result["grand_total"]
		self.assertEqual((result["paid"], result["balance"]), (total, 0.0))
		self.assertEqual(self._cash() - before, 100000)

		with self.assertRaises(frappe.ValidationError):
			bookings.cancel_booking(result["booking"], refund_amount=total + 1)

		cancelled = bookings.cancel_booking(result["booking"], refund_amount=total, payment_mode="UPI")
		self.assertEqual((cancelled["refunded"], cancelled["kept"]), (total, 0.0))
		self.assertEqual(self._outstanding(cancelled["credit_note"]), 0.0, "paid back in full")
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)
		self.assertEqual(self._cash(), before, "the refunded rupees left the cash read")

	def test_keeping_a_fully_paid_booking_raises_no_credit_note(self):
		turf = self._turf(rate=1000.0)
		result = self._book(
			turf, advance=bookings.quote(turf.name, _coming(WEDNESDAY), "19:00", 60)["grand_total"]
		)
		after_sale = self._cash()
		cancelled = bookings.cancel_booking(result["booking"], reason="No show")
		self.assertIsNone(cancelled["credit_note"])
		self.assertEqual(cancelled["kept"], result["grand_total"])
		self.assertEqual(self._cash(), after_sale)

	# ---- who may do what ------------------------------------------------- #
	def test_the_desk_books_collects_and_cancels_but_cannot_refund(self):
		turf = self._turf(rate=1000.0)
		day = _coming(WEDNESDAY)

		frappe.set_user(STAFF_USER)
		self.assertEqual(bookings.quote(turf.name, day, "19:00", 60)["amount"], 1000.0)
		result = self._book(turf, day, advance=200)
		collected = bookings.collect_payment(result["booking"], amount=100)
		self.assertEqual(collected["paid"], 300.0)
		self.assertIn(turf.name, [f["name"] for f in bookings.day_view(day)["facilities"]])

		with self.assertRaises(frappe.PermissionError):
			bookings.cancel_booking(result["booking"], refund_amount=100)
		self.assertEqual(self._status(result["booking"]), "Booked", "a refused refund cancels nothing")

		kept = bookings.cancel_booking(result["booking"], reason="No show")
		self.assertEqual((kept["status"], kept["kept"]), ("Cancelled", 300.0))

		# The turfs and their prices are the owner's.
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(
				{"doctype": "Facility", "facility_name": "BKT Staff Turf", "rate_per_hour": 500}
			).insert()

	def test_a_login_with_no_gym_role_is_refused(self):
		turf = self._turf()
		day = _coming(WEDNESDAY)
		booked = self._book(turf, day)

		frappe.set_user(VISITOR_USER)
		for call in (
			lambda: bookings.quote(turf.name, day, "20:00", 60),
			lambda: self._book(turf, day, "20:00"),
			lambda: bookings.collect_payment(booked["booking"]),
			lambda: bookings.cancel_booking(booked["booking"]),
			lambda: bookings.reschedule_booking(booked["booking"], day, "21:00"),
			lambda: bookings.day_view(day),
			lambda: bookings.outstanding_bookings(),
			lambda: bookings.get_booking_report(),
			lambda: bookings.list_facilities(),
			lambda: bookings.get_booking(booked["booking"]),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	# ---- branches -------------------------------------------------------- #
	def test_a_booking_and_its_money_belong_to_the_facilitys_branch(self):
		other = self._other_branch()
		away = self._turf(branch=other)
		home = self._turf()
		day = _coming(WEDNESDAY)
		there = self._book(away, day, advance=100)
		here = self._book(home, day)

		other_cc = frappe.db.get_value("Business Branch", other, "cost_center")
		self.assertEqual(
			frappe.db.get_value("Sales Invoice", there["sales_invoice"], "cost_center"), other_cc
		)
		self.assertEqual(
			frappe.db.get_value("Payment Entry", there["payment_entry"], "cost_center"), other_cc
		)
		self.assertEqual(frappe.db.get_value("Facility Booking", there["booking"], "branch"), other)

		sheet = bookings.day_view(day, branch=other)
		self.assertEqual([f["name"] for f in sheet["facilities"]], [away.name])
		self.assertEqual(sheet["totals"]["bookings"], 1)
		self.assertEqual(sheet["totals"]["collected"], 100.0)
		owed = {r["name"] for r in bookings.outstanding_bookings(branch=other)["rows"]}
		self.assertIn(there["booking"], owed)
		self.assertNotIn(here["booking"], owed)
		self.assertEqual(
			[f["name"] for f in bookings.list_facilities(branch=other)["facilities"]], [away.name]
		)

	def test_a_branch_manager_sees_and_books_only_their_own_ground(self):
		other = self._other_branch()
		away = self._turf(branch=other)
		home = self._turf()
		day = _coming(WEDNESDAY)
		elsewhere = self._book(home, day)
		self._limit_manager_to(other)

		frappe.set_user(MANAGER_USER)
		self.assertEqual([f["name"] for f in bookings.day_view(day)["facilities"]], [away.name])
		self.assertEqual([f["name"] for f in bookings.list_facilities()["facilities"]], [away.name])
		mine = self._book(away, day, advance=100)
		self.assertEqual(frappe.db.get_value("Facility Booking", mine["booking"], "branch"), other)
		self.assertEqual(bookings.collect_payment(mine["booking"], amount=50)["paid"], 150.0)

		for call in (
			lambda: bookings.quote(home.name, day, "20:00", 60),
			lambda: self._book(home, day, "20:00"),
			lambda: bookings.collect_payment(elsewhere["booking"]),
			lambda: bookings.cancel_booking(elsewhere["booking"]),
			lambda: bookings.get_booking(elsewhere["booking"]),
			lambda: bookings.day_view(day, branch=self.home),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	# ---- Profit First ---------------------------------------------------- #
	def test_booking_cash_is_real_revenue_the_day_it_arrives_but_not_member_revenue(self):
		"""No Profit First code was changed for bookings — this pins that none was
		needed: the cash read already counts every invoice the product raises."""
		from netgainz.net_gainz.accounting import income_report
		from netgainz.net_gainz.profit_first import instant_assessment

		def reads():
			return (
				instant_assessment._cash_topline_paise(today(), today()),
				income_report.income_for_period(today(), today())["collected"],
				billing.membership_collected_paise(today(), today()),
			)

		turf = self._turf(rate=1000.0)
		tomorrow = add_days(getdate(today()), 1)
		later = self._cash(tomorrow, add_days(tomorrow, 60))
		pf, dash, members = reads()

		quoted = bookings.quote(turf.name, _coming(WEDNESDAY), "19:00", 60)
		result = self._book(turf, advance=quoted["grand_total"] / 2)
		pf_advance, dash_advance, _ = reads()
		self.assertEqual(pf_advance - pf, 50000, "the advance: half of 1,000, GST left out")
		self.assertEqual(flt(dash_advance - dash, 2), 500.0)

		bookings.collect_payment(result["booking"])
		pf_paid, dash_paid, members_paid = reads()
		self.assertEqual(pf_paid - pf, 100000, "advance + balance = the whole price, once")
		self.assertEqual(flt(dash_paid - dash, 2), 1000.0)
		self.assertEqual(members_paid, members, "coach commissions never see a turf booking")
		# Counted when the cash arrived, not when the game is played (two weeks out).
		self.assertEqual(self._cash(tomorrow, add_days(tomorrow, 60)), later)

		# ...and at the branch it was played at.
		turf_cc = branch.branch_cost_center(turf.branch, self.company)
		self.assertGreaterEqual(billing.gym_collected_paise(today(), today(), cost_centers=[turf_cc]), 100000)

	# ---- the sheet, what is owed, and the report -------------------------- #
	def test_the_day_sheet_what_is_owed_and_the_report_agree(self):
		other = self._other_branch()
		turf = self._turf(rate=1000.0, branch=other, kind="Football 5-a-side")
		day = getdate(today())
		total = bookings.quote(turf.name, day, "06:00", 60)["grand_total"]

		paid = self._book(turf, day, "06:00", 60, name="BKT Paid", advance=total)
		owing = self._book(turf, day, "07:00", 90, name="BKT Owing", amount=1500.0, advance=200)
		dropped = self._book(turf, day, "09:00", 60, name="BKT Dropped", advance=100)
		bookings.cancel_booking(dropped["booking"], reason="No show")

		sheet = bookings.day_view(day, branch=other)
		card = next(f for f in sheet["facilities"] if f["name"] == turf.name)
		self.assertEqual(
			(card["kind"], card["slot_minutes"], card["opens_at"], card["closes_at"]),
			("Football 5-a-side", 60, "06:00:00", "23:00:00"),
		)
		self.assertEqual(
			[b["customer_name"] for b in card["bookings"]], ["BKT Paid", "BKT Owing", "BKT Dropped"]
		)
		self.assertEqual([b["status"] for b in card["bookings"]], ["Booked", "Booked", "Cancelled"])
		self.assertEqual(
			(card["bookings"][1]["start_time"], card["bookings"][1]["end_time"]), ("07:00:00", "08:30:00")
		)

		value = flt(paid["grand_total"] + owing["grand_total"], 2)
		totals = sheet["totals"]
		self.assertEqual((totals["bookings"], totals["hours"], totals["cancelled"]), (2, 2.5, 1))
		self.assertEqual(totals["value"], value)
		self.assertEqual(totals["collected"], flt(total + 200, 2))
		self.assertEqual(totals["balance"], flt(owing["grand_total"] - 200, 2))
		self.assertEqual(flt(totals["collected"] + totals["balance"], 2), totals["value"])
		self.assertEqual(totals["forfeited"], 100.0, "the dropped booking's advance was kept")

		owed = bookings.outstanding_bookings(branch=other)
		self.assertEqual([r["name"] for r in owed["rows"]], [owing["booking"]])
		self.assertEqual(owed["total"], totals["balance"])
		self.assertEqual(owed["rows"][0]["days_overdue"], 0)

		report = bookings.get_booking_report(months=1, branch=other)
		row = next(r for r in report["facilities"] if r["facility"] == turf.name)
		self.assertEqual((row["bookings"], row["hours"], row["cancelled"]), (2, 2.5, 1))
		self.assertEqual(
			(row["value"], row["collected"], row["forfeited"]), (value, flt(total + 200, 2), 100.0)
		)
		self.assertEqual(row["value_ex_tax"], 2500.0)
		self.assertEqual(report["totals"]["bookings"], 2)
		weekday = report["by_weekday"][day.weekday()]
		self.assertEqual((weekday["bookings"], weekday["hours"], weekday["value"]), (2, 2.5, value))
		self.assertEqual(len(report["by_weekday"]), 7)
		by_hour = {h["hour"]: h for h in report["by_hour"]}
		self.assertEqual(sorted(by_hour), [6, 7, 8], "the cancelled 09:00 is not occupancy")
		self.assertEqual([by_hour[h]["hours"] for h in (6, 7, 8)], [1.0, 1.0, 0.5])


# --------------------------------------------------------------------------- #
# booking prices that already include GST — the mode a business starts in
# --------------------------------------------------------------------------- #
class TestTaxInclusiveBookings(FrappeTestCase):
	""" "1,180 for the hour" means 1,180 handed over. The GST is worked out from
	inside the price, and every later step — the advance, the balance, a refund, a
	forfeit — has to stay exact against that same figure."""

	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		_purge()
		self.day = _coming(WEDNESDAY)
		self.gst = self._gst_on_a_booking()
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 1)

	def _turf(self, rate):
		return frappe.get_doc(
			{
				"doctype": "Facility",
				"facility_name": f"{PREFIX} Turf {frappe.generate_hash(length=6)}",
				"rate_per_hour": rate,
			}
		).insert(ignore_permissions=True)

	def _gst_on_a_booking(self) -> float:
		"""The GST percent this test company charges on a booking, measured the plain
		way: with the tax on top of a 1,000 price."""
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 0)
		quoted = bookings.quote(self._turf(1000.0).name, self.day, "06:00", 60)
		return flt((quoted["grand_total"] - 1000.0) / 10.0, 2)

	def _needs_18_percent(self):
		if self.gst != 18.0:
			self.skipTest(f"written for 18% GST on a booking; this test company charges {self.gst:g}%")

	def _book(self, turf, start="19:00", **kwargs):
		return bookings.create_booking(turf.name, self.day, start, 60, "BKT Player", **kwargs)

	def _outstanding(self, invoice):
		return flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"))

	def _cash(self):
		return billing.gym_collected_paise(today(), today())

	def test_a_business_starts_with_gst_inside_the_price(self):
		"""Nobody has opened Settings yet: the default must already hold."""
		frappe.db.delete("Singles", {"doctype": "Business Settings", "field": "booking_prices_include_tax"})
		self.assertTrue(bookings.prices_include_tax())
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 0)
		self.assertFalse(bookings.prices_include_tax())
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 1)
		self.assertTrue(bookings.prices_include_tax())

	def test_the_typed_price_is_what_the_customer_pays(self):
		self._needs_18_percent()
		turf = self._turf(1180.0)
		before = self._cash()

		quoted = bookings.quote(turf.name, self.day, "19:00", 60)
		self.assertTrue(quoted["includes_tax"])
		self.assertEqual((quoted["amount"], quoted["grand_total"], quoted["tax"]), (1180.0, 1180.0, 180.0))

		result = self._book(turf, advance=590)
		si = frappe.get_doc("Sales Invoice", result["sales_invoice"])
		self.assertEqual((flt(si.grand_total), flt(si.net_total)), (1180.0, 1000.0))
		self.assertTrue(si.taxes and all(tax.included_in_print_rate for tax in si.taxes))
		self.assertEqual((result["amount"], result["grand_total"], result["tax"]), (1180.0, 1180.0, 180.0))
		self.assertEqual((result["paid"], result["balance"]), (590.0, 590.0))
		self.assertEqual(self._cash() - before, 50000, "590 of the 1,180 came in: 500.00 before GST")

		bookings.collect_payment(result["booking"])
		self.assertEqual(self._cash() - before, 100000, "paid in full: 1,000.00 before GST")

		row = bookings.get_booking(result["booking"])
		self.assertEqual((row["amount"], row["grand_total"], row["tax"]), (1180.0, 1180.0, 180.0))
		self.assertEqual((row["paid"], row["balance"], row["channel"]), (1180.0, 0.0, None))

	def test_the_setting_decides_whether_gst_is_inside_or_on_top(self):
		self._needs_18_percent()
		turf = self._turf(1000.0)
		self.assertEqual(bookings.quote(turf.name, self.day, "19:00", 60)["grand_total"], 1000.0)
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 0)
		on_top = bookings.quote(turf.name, self.day, "19:00", 60)
		self.assertEqual((on_top["amount"], on_top["grand_total"], on_top["tax"]), (1000.0, 1180.0, 180.0))
		self.assertFalse(on_top["includes_tax"])

	def test_cancelling_stays_exact_with_the_gst_inside(self):
		self._needs_18_percent()
		before = self._cash()

		# Nothing paid: the whole charge is credited away and no cash moves.
		unpaid = self._book(self._turf(1180.0))
		cancelled = bookings.cancel_booking(unpaid["booking"])
		note = frappe.db.get_value("Sales Invoice", cancelled["credit_note"], ["grand_total", "net_total"])
		self.assertEqual((flt(note[0]), flt(note[1])), (-1180.0, -1000.0))
		self.assertEqual(self._outstanding(unpaid["sales_invoice"]), 0.0)
		self.assertEqual(self._cash(), before)

		# An advance kept: only the unpaid 590 is credited; the 500.00 stays income.
		forfeit = self._book(self._turf(1180.0), advance=590)
		kept = bookings.cancel_booking(forfeit["booking"], reason="No show")
		self.assertEqual(
			flt(frappe.db.get_value("Sales Invoice", kept["credit_note"], "grand_total")), -590.0
		)
		self.assertEqual((kept["refunded"], kept["kept"]), (0.0, 590.0))
		self.assertEqual(self._outstanding(forfeit["sales_invoice"]), 0.0)
		self.assertEqual(self._outstanding(kept["credit_note"]), 0.0)
		self.assertEqual(self._cash() - before, 50000)

		# 590 paid, 236 handed back: 354 kept, which is 300.00 before GST.
		partial = self._book(self._turf(1180.0), advance=590)
		refunded = bookings.cancel_booking(partial["booking"], refund_amount=236, payment_mode="Cash")
		note = frappe.db.get_value("Sales Invoice", refunded["credit_note"], ["grand_total", "net_total"])
		self.assertEqual((flt(note[0]), flt(note[1])), (-826.0, -700.0), "the unpaid 590 plus the 236")
		self.assertEqual((refunded["refunded"], refunded["kept"]), (236.0, 354.0))
		self.assertEqual(self._outstanding(partial["sales_invoice"]), 0.0)
		self.assertEqual(self._outstanding(refunded["credit_note"]), 0.0)
		self.assertEqual(self._cash() - before, 50000 + 30000)

	def test_a_price_with_paise_is_not_rounded_away(self):
		"""Half an hour at 1,125 an hour is 562.50. That is what was quoted, so that
		is what is owed — not 563 because the books like round numbers."""
		turf = self._turf(1125.0)
		quoted = bookings.quote(turf.name, self.day, "19:00", 30)
		self.assertEqual((quoted["amount"], quoted["grand_total"]), (562.5, 562.5))
		result = bookings.create_booking(turf.name, self.day, "19:00", 30, "BKT Player", advance=562.5)
		self.assertEqual((result["amount"], result["grand_total"], result["balance"]), (562.5, 562.5, 0.0))
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)

	def test_an_awkward_price_still_adds_up_to_the_paisa(self):
		"""1,000 with the tax inside does not split into round numbers. Whatever the
		rate, the customer is asked for exactly 1,000 and the parts add back up."""
		turf = self._turf(1000.0)
		before = self._cash()
		result = self._book(turf, advance=1000)
		si = frappe.get_doc("Sales Invoice", result["sales_invoice"])
		self.assertEqual(flt(si.grand_total), 1000.0)
		self.assertEqual(result["grand_total"], 1000.0)
		self.assertEqual(flt(flt(si.net_total) + result["tax"], 2), 1000.0)
		self.assertEqual(self._cash() - before, calc.to_paise(si.net_total))

		cancelled = bookings.cancel_booking(result["booking"], refund_amount=333, payment_mode="Cash")
		self.assertEqual(
			flt(frappe.db.get_value("Sales Invoice", cancelled["credit_note"], "grand_total")), -333.0
		)
		self.assertEqual((cancelled["refunded"], cancelled["kept"]), (333.0, 667.0))
		self.assertEqual(self._outstanding(result["sales_invoice"]), 0.0)
		self.assertEqual(self._outstanding(cancelled["credit_note"]), 0.0)
		kept_before_gst = calc.to_paise(667.0 * flt(si.net_total) / 1000.0)
		self.assertAlmostEqual(self._cash() - before, kept_before_gst, delta=1)
