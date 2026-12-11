# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Booking apps: the customer pays the app, the app pays the business later, less
its cut.

Pinned:

* adding an app sets up its own books silently — a way of paying named after it, a
  "held" ledger that is never the bank, one shared Pass-Through category for the
  cut — and saving it again creates nothing twice;
* money paid in the app is collected cash the day the customer paid, but it sits in
  the held ledger, not the bank; ``held`` is that ledger's balance;
* a payout moves what arrived into the bank, files what the app kept as Pass-Through
  (so it comes off Real Revenue), brings ``held`` down by both, and is NOT income a
  second time; it cannot be for more than the app is holding;
* the cut leaves the held ledger even when expenses are not being posted to the books;
* a refund through the app comes out of what the app is holding;
* adding apps and recording payouts is the owner's; the desk may list them and book
  through them.

Every figure is asserted as a before / after difference on records this module made:
the site it runs on may hold other bookings and other money.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, payment_modes
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.doctype.booking_channel.booking_channel import COMMISSION_CATEGORY
from netgainz.net_gainz.operations import bookings, channels
from netgainz.net_gainz.profit_first import accounts as pf_accounts
from netgainz.net_gainz.profit_first import calc
from netgainz.net_gainz.profit_first import instant_assessment as ia

STAFF_USER = "bkc-frontdesk@example.com"
OWNER_USER = "bkc-owner@example.com"
VISITOR_USER = "bkc-visitor@example.com"


def _coming_wednesday():
	day = add_days(getdate(today()), 14)
	return add_days(day, (2 - day.weekday()) % 7)


class TestBookingChannels(FrappeTestCase):
	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		self.company = pf_accounts.default_company()
		for email, role in (
			(STAFF_USER, permissions.GYM_STAFF),
			(OWNER_USER, permissions.GYM_OWNER),
			(VISITOR_USER, None),
		):
			self._user(email, role)
		frappe.db.set_single_value("Business Settings", "booking_prices_include_tax", 1)
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 1)
		self.day = _coming_wednesday()
		self.app = channels.save_channel(f"BKC App {frappe.generate_hash(length=5)}", 10)["name"]
		self.held_account = frappe.db.get_value("Booking Channel", self.app, "clearing_account")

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

	def _turf(self, rate=1000.0):
		return frappe.get_doc(
			{
				"doctype": "Facility",
				"facility_name": f"BKC Turf {frappe.generate_hash(length=6)}",
				"rate_per_hour": rate,
			}
		).insert(ignore_permissions=True)

	def _book_in_app(self, paid=1000.0, rate=1000.0, start="19:00", **kwargs):
		"""A slot booked through the app, with ``paid`` taken by the app."""
		return bookings.create_booking(
			self._turf(rate).name,
			self.day,
			start,
			60,
			"BKC Player",
			advance=paid,
			channel=self.app,
			**kwargs,
		)

	def _held(self):
		return channels.held(self.app)

	def _balance(self, account):
		return channels.ledger_balances([account]).get(account, 0.0)

	def _bank(self):
		return frappe.db.get_value("Company", self.company, "default_bank_account")

	def _cash(self, start=None, end=None):
		return billing.gym_collected_paise(start or today(), end or today())

	def _pass_through(self):
		month = getdate(today())
		buckets, _ = ia._expense_buckets_paise(get_first_day(month), get_last_day(month), True)
		return buckets[calc.PASS_THROUGH]

	# ---- adding an app ---------------------------------------------------- #
	def test_adding_an_app_sets_up_its_books_and_saving_again_adds_nothing(self):
		app = frappe.get_doc("Booking Channel", self.app)
		self.assertEqual(app.mode_of_payment, self.app)
		self.assertEqual(frappe.db.get_value("Mode of Payment", self.app, "type"), "Bank")

		ledger = frappe.db.get_value(
			"Account",
			app.clearing_account,
			["account_name", "account_type", "is_group", "company"],
			as_dict=True,
		)
		self.assertEqual(ledger.account_name, f"{self.app} - held")
		self.assertEqual((ledger.account_type, ledger.is_group, ledger.company), ("Bank", 0, self.company))
		self.assertNotEqual(app.clearing_account, self._bank(), "held money is not money in the bank")
		self.assertEqual(payment_modes.paid_to_account(self.company, self.app), app.clearing_account)

		category = frappe.db.get_value(
			"Expense Category", app.expense_category, ["name", "pf_bucket", "expense_account"], as_dict=True
		)
		self.assertEqual((category.name, category.pf_bucket), (COMMISSION_CATEGORY, "Pass-Through"))
		self.assertTrue(category.expense_account, "the cut has a ledger to post to")

		counts = (
			frappe.db.count("Mode of Payment"),
			frappe.db.count("Account"),
			frappe.db.count("Expense Category"),
		)
		row = channels.save_channel(name=self.app, commission_percent=12, is_active=1)
		self.assertEqual((row["name"], row["commission_percent"], row["is_active"]), (self.app, 12.0, 1))
		self.assertEqual(row["held"], 0.0)
		self.assertIsNone(row["last_payout_on"])
		self.assertEqual(
			(
				frappe.db.count("Mode of Payment"),
				frappe.db.count("Account"),
				frappe.db.count("Expense Category"),
			),
			counts,
			"saving again creates nothing",
		)
		self.assertEqual(
			frappe.db.get_value("Booking Channel", self.app, "clearing_account"), app.clearing_account
		)

		# A second app gets its own ledger and shares the one category.
		other = channels.save_channel(f"BKC Other {frappe.generate_hash(length=5)}", 8)["name"]
		second = frappe.get_doc("Booking Channel", other)
		self.assertNotEqual(second.clearing_account, app.clearing_account)
		self.assertEqual(second.expense_category, COMMISSION_CATEGORY)
		self.assertEqual(frappe.db.count("Expense Category"), counts[2])

	def test_an_app_may_not_take_the_name_of_a_way_of_paying(self):
		for name in ("UPI", "upi", " Cash ", "Bank Transfer"):
			with self.assertRaises(frappe.ValidationError, msg=name):
				channels.save_channel(name, 5)
		# ...nor of a payment mode the books already have for something else.
		taken = [*payment_modes.PAYMENT_MODES, *frappe.get_all("Booking Channel", pluck="name")]
		stock_mode = frappe.db.get_value("Mode of Payment", {"name": ["not in", taken]})
		if stock_mode:
			with self.assertRaises(frappe.ValidationError):
				channels.save_channel(stock_mode, 5)
		# ...nor the name of an app that is already there.
		with self.assertRaises(frappe.ValidationError):
			channels.save_channel(self.app, 5)
		with self.assertRaises(frappe.ValidationError):
			channels.save_channel(f"BKC Greedy {frappe.generate_hash(length=4)}", 100)

	def test_the_held_ledger_is_never_adopted_as_the_bank(self):
		frappe.db.set_value("Company", self.company, "default_bank_account", None)
		frappe.clear_document_cache("Company", self.company)

		fresh = channels.save_channel(f"BKC Fresh {frappe.generate_hash(length=5)}", 5)["name"]
		held = frappe.db.get_value("Booking Channel", fresh, "clearing_account")
		bank = self._bank()
		self.assertTrue(bank, "a real bank ledger was made first")
		self.assertNotIn(bank, (held, self.held_account))

		frappe.db.set_value("Company", self.company, "default_bank_account", None)
		frappe.clear_document_cache("Company", self.company)
		adopted = payment_modes.paid_to_account(self.company, "UPI")
		self.assertNotIn(adopted, (held, self.held_account))

	# ---- money paid in the app -------------------------------------------- #
	def test_money_paid_in_the_app_is_held_and_is_income_the_day_it_was_paid(self):
		tomorrow = add_days(getdate(today()), 1)
		cash, later, bank = (
			self._cash(),
			self._cash(tomorrow, add_days(tomorrow, 60)),
			self._balance(self._bank()),
		)

		# 1,000 of a 2,000 slot paid in the app; `payment_mode` is ignored for it.
		result = self._book_in_app(paid=1000.0, rate=2000.0, payment_mode="Cash", source="Phone")

		pe = frappe.get_doc("Payment Entry", result["payment_entry"])
		self.assertEqual((pe.mode_of_payment, pe.paid_to), (self.app, self.held_account))
		self.assertEqual(self._held(), 1000.0, "the app owes the business 1,000")
		self.assertEqual(self._balance(self._bank()), bank, "and none of it is in the bank")

		booking = frappe.get_doc("Facility Booking", result["booking"])
		self.assertEqual((booking.channel, booking.source), (self.app, "Online App"))
		self.assertEqual((result["channel"], result["paid"], result["balance"]), (self.app, 1000.0, 1000.0))

		si = frappe.db.get_value(
			"Sales Invoice", result["sales_invoice"], ["net_total", "grand_total"], as_dict=True
		)
		counted = calc.to_paise(1000.0 * flt(si.net_total) / flt(si.grand_total))
		self.assertGreater(counted, 0)
		self.assertEqual(self._cash() - cash, counted, "collected cash today, GST left out")
		self.assertEqual(self._cash(tomorrow, add_days(tomorrow, 60)), later)

		# The rest is paid at the gate like any balance, and never touches the app.
		gate = bookings.collect_payment(result["booking"], payment_mode="Cash")
		self.assertEqual((gate["paid"], gate["balance"]), (2000.0, 0.0))
		self.assertEqual(self._held(), 1000.0)

		listed = {r["name"]: r for r in channels.list_channels()["channels"]}
		self.assertEqual(listed[self.app]["held"], 1000.0)
		self.assertEqual(bookings.get_booking(result["booking"])["channel"], self.app)

	# ---- payouts ---------------------------------------------------------- #
	def test_a_payout_clears_what_was_held_and_files_the_apps_cut(self):
		booked = self._book_in_app(paid=1000.0)
		cash, cut, bank = self._cash(), self._pass_through(), self._balance(self._bank())

		frappe.set_user(OWNER_USER)
		out = channels.record_payout(self.app, received=900, fees=100, reference="UTR-BKC-1", notes="Week 50")
		frappe.set_user("Administrator")

		self.assertEqual(
			set(out), {"payout", "gross", "fees", "received", "held_after", "expense", "payment_entry"}
		)
		self.assertEqual(
			(out["gross"], out["fees"], out["received"], out["held_after"]), (1000.0, 100.0, 900.0, 0.0)
		)
		self.assertEqual(self._held(), 0.0, "nothing is owed any more")
		self.assertEqual(self._balance(self._bank()) - bank, 900.0, "what arrived is in the bank")
		self.assertEqual(self._pass_through() - cut, 10000, "the app's cut comes off Real Revenue")
		self.assertEqual(self._cash(), cash, "a payout is not income a second time")

		transfer = frappe.get_doc("Payment Entry", out["payment_entry"])
		self.assertEqual((transfer.docstatus, transfer.payment_type), (1, "Internal Transfer"))
		self.assertEqual((transfer.paid_from, transfer.paid_to), (self.held_account, self._bank()))
		self.assertEqual((flt(transfer.paid_amount), transfer.reference_no), (900.0, "UTR-BKC-1"))

		expense = frappe.get_doc("Expense", out["expense"])
		self.assertEqual(
			(expense.docstatus, expense.category, expense.payment_mode), (1, COMMISSION_CATEGORY, self.app)
		)
		self.assertEqual((flt(expense.amount), expense.vendor, str(expense.date)), (100.0, self.app, today()))
		self.assertTrue(expense.journal_entry)

		payout = frappe.get_doc("Channel Payout", out["payout"])
		self.assertEqual((payout.expense, payout.payment_entry), (out["expense"], out["payment_entry"]))
		self.assertEqual((flt(payout.gross), str(payout.payout_date)), (1000.0, today()))

		statement = channels.channel_statement(self.app)
		self.assertEqual((statement["channel"], statement["held"]), (self.app, 0.0))
		self.assertEqual(
			statement["payouts"],
			[
				{
					"name": out["payout"],
					"payout_date": today(),
					"gross": 1000.0,
					"fees": 100.0,
					"received": 900.0,
					"reference": "UTR-BKC-1",
				}
			],
		)
		paid = statement["payments"][0]
		self.assertEqual(
			(paid["kind"], paid["amount"], paid["booking"]), ("payment", 1000.0, booked["booking"])
		)
		self.assertEqual((paid["customer_name"], paid["booking_date"]), ("BKC Player", str(self.day)))
		self.assertTrue(paid["facility_name"].startswith("BKC Turf"))
		listed = {r["name"]: r for r in channels.list_channels(include_inactive=1)["channels"]}
		self.assertEqual(listed[self.app]["last_payout_on"], today())

		# In the books, so neither edited nor deleted.
		payout.received = 950
		with self.assertRaises(frappe.ValidationError):
			payout.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Channel Payout", out["payout"], ignore_permissions=True)

	def test_a_payout_without_a_cut_only_moves_the_money(self):
		self._book_in_app(paid=1000.0)
		cut = self._pass_through()
		out = channels.record_payout(self.app, received=600)
		self.assertIsNone(out["expense"])
		self.assertEqual((out["gross"], out["held_after"]), (600.0, 400.0))
		self.assertEqual(self._pass_through(), cut)

	def test_a_payout_for_more_than_is_held_is_refused_and_leaves_nothing_behind(self):
		self._book_in_app(paid=1000.0)
		bank = self._balance(self._bank())

		with self.assertRaises(frappe.ValidationError) as refused:
			channels.record_payout(self.app, received=1000, fees=100)
		self.assertIn("has probably not been entered", str(refused.exception))
		for kwargs in (
			{"received": 0},
			{"received": 500, "fees": -1},
			{"received": 500, "payout_date": add_days(getdate(today()), 1)},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(kwargs)):
				channels.record_payout(self.app, **kwargs)

		self.assertEqual(self._held(), 1000.0)
		self.assertEqual(self._balance(self._bank()), bank)
		self.assertEqual(frappe.db.count("Channel Payout", {"channel": self.app}), 0)
		self.assertEqual(frappe.db.count("Expense", {"payment_mode": self.app}), 0)

	def test_the_cut_leaves_the_held_ledger_even_when_expenses_are_not_posted(self):
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 0)
		self._book_in_app(paid=1000.0)
		cut = self._pass_through()

		out = channels.record_payout(self.app, received=900, fees=100)

		self.assertEqual(
			(out["held_after"], self._held()), (0.0, 0.0), "or the app would still seem to owe 100"
		)
		expense = frappe.get_doc("Expense", out["expense"])
		self.assertTrue(expense.journal_entry, "this one expense is posted whatever the switch says")
		self.assertEqual(frappe.db.get_value("Journal Entry", expense.journal_entry, "docstatus"), 1)
		self.assertEqual(self._pass_through() - cut, 10000)
		# Turning the switch on later finds nothing left to post for it.
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 1)
		self.assertNotIn(
			out["expense"],
			frappe.get_all("Expense", filters={"journal_entry": ["is", "not set"]}, pluck="name"),
		)

	# ---- refunds ---------------------------------------------------------- #
	def test_a_refund_through_the_app_comes_out_of_what_it_holds(self):
		booked = self._book_in_app(paid=1000.0)
		cash = self._cash()

		cancelled = bookings.cancel_booking(
			booked["booking"], refund_amount=400, reason="Rained off", payment_mode=self.app
		)

		refund = frappe.get_doc("Payment Entry", cancelled["refund_payment"])
		self.assertEqual(
			(refund.payment_type, refund.mode_of_payment, refund.paid_from),
			("Pay", self.app, self.held_account),
		)
		self.assertEqual(self._held(), 600.0, "the app now owes 400 less")
		self.assertLess(self._cash(), cash, "and the refunded part left the cash read")
		kinds = [
			(p["kind"], p["amount"], p["booking"]) for p in channels.channel_statement(self.app)["payments"]
		]
		self.assertIn(("refund", 400.0, booked["booking"]), kinds)
		self.assertIn(("payment", 1000.0, booked["booking"]), kinds)

	# ---- who may do what -------------------------------------------------- #
	def test_only_the_owner_adds_apps_and_records_payouts(self):
		self._book_in_app(paid=1000.0)

		frappe.set_user(STAFF_USER)
		self.assertIn(self.app, [r["name"] for r in channels.list_channels()["channels"]])
		self.assertEqual(channels.channel_statement(self.app)["held"], 1000.0)
		desk = self._book_in_app(paid=500.0, start="20:00")
		self.assertEqual(desk["channel"], self.app, "the desk may book through an app")
		with self.assertRaises(frappe.PermissionError):
			channels.save_channel("BKC Staff App", 5)
		with self.assertRaises(frappe.PermissionError):
			channels.save_channel(name=self.app, commission_percent=0, is_active=0)
		with self.assertRaises(frappe.PermissionError):
			channels.record_payout(self.app, received=100)

		frappe.set_user(VISITOR_USER)
		for call in (
			lambda: channels.list_channels(),
			lambda: channels.channel_statement(self.app),
			lambda: channels.record_payout(self.app, received=100),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_a_switched_off_app_takes_no_bookings_but_still_shows_what_it_owes(self):
		idle = channels.save_channel(f"BKC Idle {frappe.generate_hash(length=5)}", 5)["name"]
		channels.save_channel(name=idle, commission_percent=5, is_active=0)
		self._book_in_app(paid=1000.0)
		channels.save_channel(name=self.app, commission_percent=10, is_active=0)

		with self.assertRaises(frappe.ValidationError):
			self._book_in_app(paid=100.0, start="21:00")
		with self.assertRaises(frappe.ValidationError):
			bookings.create_booking(
				self._turf().name, self.day, "19:00", 60, "BKC Player", channel="BKC No Such App"
			)

		listed = [r["name"] for r in channels.list_channels()["channels"]]
		self.assertIn(self.app, listed, "it still holds 1,000")
		self.assertNotIn(idle, listed, "off and owing nothing")
		self.assertIn(idle, [r["name"] for r in channels.list_channels(include_inactive=1)["channels"]])

	# ---- the expense form -------------------------------------------------- #
	def test_an_expense_may_be_paid_from_an_app_but_from_nothing_made_up(self):
		def expense(mode):
			return frappe.get_doc(
				{
					"doctype": "Expense",
					"date": today(),
					"category": COMMISSION_CATEGORY,
					"amount": 50,
					"payment_mode": mode,
				}
			)

		for mode in payment_modes.PAYMENT_MODES:
			expense(mode).validate()
		with self.assertRaises(frappe.ValidationError):
			expense("Barter").validate()

		self._book_in_app(paid=1000.0)
		paid_from_app = expense(self.app).insert(ignore_permissions=True)
		self.assertTrue(paid_from_app.journal_entry)
		self.assertEqual(self._held(), 950.0, "the expense came out of what the app holds")
