# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""The equipment register: what the business owns, what it costs to keep, and when
it will need replacing.

Pinned:

* a purchase recorded from the register is ONE expense that Profit First counts in
  Operating Expenses the month the cash left, while the books put it on a
  fixed-asset ledger — not in any profit-and-loss account — and nothing can re-point
  that ledger at one;
* something already owned posts nothing; small gear is a plain expense;
* the indicative value and the monthly reserve are straight-line by whole months,
  never below zero, and are shown only for what is still held;
* a paid repair is an operating expense tied to the item and shows in its history
  and its running cost — as does one typed straight into the expense form; a free
  service posts nothing but still moves the next-service date;
* a sale brings cash in against the asset ledger and is NOT income;
* the reminders say the right thing, once a day, and can be switched off;
* the desk may log a service; buying, retiring and selling are the owner's; a
  branch manager sees only their own branch's equipment.

Every figure is asserted on records this module made, as a before / after
difference: the site it runs on may hold other equipment and other money.
"""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, payment_modes
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.doctype.expense.expense import _provision_category_account
from netgainz.net_gainz.operations import channels, equipment
from netgainz.net_gainz.profit_first import accounts as pf_accounts
from netgainz.net_gainz.profit_first import calc
from netgainz.net_gainz.profit_first import instant_assessment as ia

STAFF_USER = "eqt-desk@example.com"
MANAGER_USER = "eqt-site-manager@example.com"
VISITOR_USER = "eqt-visitor@example.com"

ROW_KEYS = {
	"name",
	"equipment_name",
	"category",
	"branch",
	"facility",
	"quantity",
	"is_asset",
	"purchase_date",
	"purchase_cost",
	"vendor",
	"serial_no",
	"warranty_until",
	"service_every_days",
	"last_service_on",
	"next_service_on",
	"useful_life_years",
	"status",
	"age_months",
	"book_value",
	"repairs_total",
	"monthly_reserve",
	"attention",
}


# --------------------------------------------------------------------------- #
# the indicative figures — pure maths, no database
# --------------------------------------------------------------------------- #
class TestEquipmentMaths(unittest.TestCase):
	def test_age_is_counted_in_whole_months(self):
		self.assertEqual(equipment.age_in_months("2024-01-15", "2026-07-15"), 30)
		self.assertEqual(equipment.age_in_months("2024-01-15", "2026-07-14"), 29, "a day short of the month")
		self.assertEqual(equipment.age_in_months("2026-07-01", "2026-07-20"), 0)
		self.assertEqual(equipment.age_in_months("2027-01-01", "2026-07-20"), 0, "never negative")
		self.assertIsNone(equipment.age_in_months(None, "2026-07-20"))

	def test_the_value_falls_in_a_straight_line_and_stops_at_zero(self):
		self.assertEqual(equipment.indicative_value(60000, 5, 0), 60000.0)
		self.assertEqual(equipment.indicative_value(60000, 5, 30), 30000.0)
		self.assertEqual(equipment.indicative_value(60000, 5, 59), 1000.0)
		self.assertEqual(equipment.indicative_value(60000, 5, 60), 0.0)
		self.assertEqual(equipment.indicative_value(60000, 5, 72), 0.0, "past its life, not below zero")
		self.assertEqual(equipment.indicative_value(1000, 3, 1), 972.22, "to the paisa")
		# Nothing to write it down by: it stays at cost.
		self.assertEqual(equipment.indicative_value(60000, 5, None), 60000.0)
		self.assertEqual(equipment.indicative_value(60000, 0, 30), 60000.0)
		self.assertEqual(equipment.indicative_value(0, 5, 30), 0.0)

	def test_the_monthly_reserve_is_the_cost_spread_over_the_life(self):
		self.assertEqual(equipment.monthly_reserve(60000, 5), 1000.0)
		self.assertEqual(equipment.monthly_reserve(100000, 7), 1190.48)
		self.assertEqual(equipment.monthly_reserve(60000, 0), 0.0)
		self.assertEqual(equipment.monthly_reserve(0, 5), 0.0)

	def test_what_needs_attention_is_said_in_plain_words(self):
		on = "2026-07-20"

		def says(**item):
			return equipment.attention_for(
				frappe._dict({"status": "In use", "is_asset": 1, "useful_life_years": 5, **item}), on
			)

		self.assertEqual(says(), [])
		self.assertEqual(says(next_service_on="2026-07-17"), ["Service due 3 days ago"])
		self.assertEqual(says(next_service_on="2026-07-19"), ["Service due 1 day ago"])
		self.assertEqual(says(next_service_on="2026-07-20"), ["Service due today"])
		self.assertEqual(says(next_service_on="2026-07-25"), ["Service due in 5 days"])
		self.assertEqual(says(next_service_on="2026-08-03"), ["Service due in 14 days"])
		self.assertEqual(says(next_service_on="2026-08-04"), [], "more than a fortnight off")
		self.assertEqual(says(warranty_until="2026-08-09"), [], "20 days off: outside the fortnight")
		self.assertEqual(says(warranty_until="2026-08-03"), ["Warranty ends in 14 days"])
		self.assertEqual(says(warranty_until="2026-07-30"), ["Warranty ends in 10 days"])
		self.assertEqual(says(warranty_until="2026-07-19"), [], "an ended warranty is not news")
		self.assertEqual(says(purchase_date="2021-07-20"), ["Past its expected life"])
		self.assertEqual(says(purchase_date="2021-07-21"), [], "a day short of five years")
		self.assertEqual(says(purchase_date="2015-01-01", is_asset=0), [], "small gear has no expected life")
		self.assertEqual(
			says(status="Under repair", next_service_on="2026-07-10", warranty_until="2026-07-21"),
			["Under repair", "Service due 10 days ago", "Warranty ends in 1 day"],
		)
		self.assertEqual(says(status="Sold", next_service_on="2026-07-10"), [], "gone is gone")
		self.assertEqual(says(status="Retired", purchase_date="2010-01-01"), [])


# --------------------------------------------------------------------------- #
# the register and its money
# --------------------------------------------------------------------------- #
class TestEquipment(FrappeTestCase):
	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		self.company = pf_accounts.default_company()
		self.home = branch.ensure_default_branch(self.company)
		for email, role in (
			(STAFF_USER, permissions.GYM_STAFF),
			(MANAGER_USER, permissions.GYM_STAFF),
			(VISITOR_USER, None),
		):
			self._user(email, role)
		frappe.db.delete("User Permission", {"user": MANAGER_USER})
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 1)
		frappe.db.set_single_value("Business Settings", "equipment_reminders_enabled", 1)
		self.ledger = equipment.asset_ledger(self.company)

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

	def _site(self):
		"""A branch of its own, so branch-wide totals hold only this test's equipment."""
		return branch.create_branch(f"EQT Site {frappe.generate_hash(length=5)}")["name"]

	def _add(self, label, **fields):
		return equipment.save_equipment(f"EQT {label} {frappe.generate_hash(length=5)}", **fields)

	def _opex(self):
		month = getdate(today())
		buckets, _ = ia._expense_buckets_paise(get_first_day(month), get_last_day(month), True)
		return buckets[calc.OPEX]

	def _balance(self, account):
		return channels.ledger_balances([account]).get(account, 0.0)

	def _cash(self):
		return billing.gym_collected_paise(today(), today())

	def _root_type(self, account):
		return frappe.db.get_value("Account", account, "root_type")

	def _postings(self, journal_entry):
		return frappe.get_all(
			"GL Entry",
			filters={"voucher_no": journal_entry, "is_cancelled": 0},
			fields=["account", "debit", "credit"],
		)

	# ---- buying ----------------------------------------------------------- #
	def test_a_recorded_purchase_is_on_the_balance_sheet_not_the_profit_and_loss(self):
		site = self._site()
		opex, held_at_cost, cash = self._opex(), self._balance(self.ledger), self._cash()

		row = self._add(
			"Treadmill",
			category="Cardio",
			branch_name=site,
			purchase_date=today(),
			purchase_cost=60000,
			vendor="EQT Fitness Supplies",
			serial_no="TM-0042",
			record_purchase=1,
			payment_mode="Bank Transfer",
		)

		self.assertLessEqual(ROW_KEYS, set(row), "every key the app reads is there")
		self.assertEqual(
			(row["status"], row["branch"], row["is_asset"], row["quantity"]), ("In use", site, 1, 1)
		)
		self.assertEqual(
			(row["purchase_cost"], row["book_value"], row["monthly_reserve"]), (60000.0, 60000.0, 1000.0)
		)
		self.assertEqual((row["age_months"], row["repairs_total"], row["attention"]), (0, 0.0, []))

		item = frappe.get_doc("Equipment", row["name"])
		self.assertEqual(frappe.db.count("Expense", {"equipment": item.name}), 1, "ONE expense")
		expense = frappe.get_doc("Expense", item.purchase_expense)
		self.assertEqual(
			(expense.docstatus, expense.category, flt(expense.amount)),
			(1, equipment.PURCHASE_CATEGORY, 60000.0),
		)
		self.assertEqual(
			(expense.equipment, expense.vendor, expense.payment_mode),
			(item.name, "EQT Fitness Supplies", "Bank Transfer"),
		)
		self.assertEqual((str(expense.date), expense.branch), (today(), site))

		# Profit First is cash-based: the cash left this month, so it is in the bucket.
		self.assertEqual(self._opex() - opex, 6000000)
		self.assertEqual(
			frappe.db.get_value("Expense Category", equipment.PURCHASE_CATEGORY, "pf_bucket"),
			"Operating Expenses",
		)
		# The books: a fixed asset at cost, and no profit-and-loss account touched.
		self.assertEqual(
			frappe.db.get_value("Account", self.ledger, ["root_type", "account_type", "is_group"]),
			("Asset", "Fixed Asset", 0),
		)
		postings = self._postings(expense.journal_entry)
		self.assertEqual(
			[(p.account, flt(p.debit)) for p in postings if flt(p.debit)], [(self.ledger, 60000.0)]
		)
		self.assertTrue(postings and all(self._root_type(p.account) != "Expense" for p in postings))
		self.assertEqual(self._balance(self.ledger) - held_at_cost, 60000.0)
		self.assertEqual(self._cash(), cash, "buying a machine is not collected cash either way")

		# In the books, so the item alone cannot say it cost something else.
		with self.assertRaises(frappe.ValidationError):
			equipment.save_equipment(
				name=item.name,
				equipment_name=item.equipment_name,
				purchase_date=today(),
				purchase_cost=50000,
			)
		renamed = equipment.save_equipment(
			name=item.name,
			equipment_name="EQT Treadmill by the window",
			category="Cardio",
			purchase_date=today(),
			purchase_cost=60000,
			vendor="EQT Fitness Supplies",
			record_purchase=1,
		)
		self.assertEqual(renamed["equipment_name"], "EQT Treadmill by the window")
		self.assertEqual(
			frappe.db.count("Expense", {"equipment": item.name}), 1, "an edit never buys it twice"
		)

	def test_nothing_can_point_the_purchase_ledger_at_an_expense_account(self):
		frappe.db.set_value("Expense Category", equipment.PURCHASE_CATEGORY, "expense_account", None)
		self.assertEqual(_provision_category_account(equipment.PURCHASE_CATEGORY, self.company), self.ledger)
		self.assertEqual(
			frappe.db.get_value("Expense Category", equipment.PURCHASE_CATEGORY, "expense_account"),
			self.ledger,
		)
		self.assertEqual(
			equipment.asset_ledger(self.company), self.ledger, "and asking again changes nothing"
		)

	def test_something_already_owned_posts_nothing(self):
		opex, held_at_cost = self._opex(), self._balance(self.ledger)
		bought = add_months(getdate(today()), -24)

		row = self._add("Squat Rack", purchase_date=bought, purchase_cost=80000, vendor="EQT Old Supplier")

		item = frappe.get_doc("Equipment", row["name"])
		self.assertIsNone(item.purchase_expense)
		self.assertEqual(frappe.db.count("Expense", {"equipment": item.name}), 0)
		self.assertEqual((self._opex(), self._balance(self.ledger)), (opex, held_at_cost))
		self.assertEqual((row["age_months"], row["book_value"]), (24, 48000.0), "24 of 60 months gone")

		history = equipment.equipment_detail(item.name)["history"]
		self.assertEqual(
			[(h["kind"], h["amount"], h["expense"]) for h in history], [("Purchase", 80000.0, None)]
		)
		# Asking to record a purchase that cost nothing records nothing.
		free = self._add("Donated Bench", record_purchase=1, purchase_cost=0)
		self.assertIsNone(frappe.db.get_value("Equipment", free["name"], "purchase_expense"))

	def test_small_gear_is_a_plain_expense_and_carries_no_value(self):
		opex, held_at_cost = self._opex(), self._balance(self.ledger)

		row = self._add(
			"Footballs",
			category="Balls",
			quantity=12,
			is_asset=0,
			purchase_cost=2400,
			record_purchase=1,
			payment_mode="UPI",
		)

		expense = frappe.get_doc("Expense", frappe.db.get_value("Equipment", row["name"], "purchase_expense"))
		self.assertEqual(
			(expense.docstatus, expense.category, flt(expense.amount)), (1, equipment.GEAR_CATEGORY, 2400.0)
		)
		account = frappe.db.get_value("Expense Category", equipment.GEAR_CATEGORY, "expense_account")
		self.assertEqual(self._root_type(account), "Expense", "an ordinary cost of the month")
		self.assertEqual(self._opex() - opex, 240000)
		self.assertEqual(self._balance(self.ledger), held_at_cost, "nothing went on the balance sheet")
		self.assertEqual(
			(row["quantity"], row["is_asset"], row["book_value"], row["monthly_reserve"]), (12, 0, 0.0, 0.0)
		)

	def test_the_register_adds_up_value_and_reserve_for_what_is_held(self):
		site = self._site()
		newer = self._add(
			"Bike", branch_name=site, purchase_date=add_months(getdate(today()), -30), purchase_cost=60000
		)
		older = self._add(
			"Rower", branch_name=site, purchase_date=add_months(getdate(today()), -72), purchase_cost=60000
		)
		self._add("Cones", branch_name=site, is_asset=0, purchase_cost=500, category="Small gear")

		listed = equipment.list_equipment(branch=site)
		rows = {r["name"]: r for r in listed["items"]}
		self.assertEqual(len(rows), 3)
		self.assertEqual(
			(rows[newer["name"]]["age_months"], rows[newer["name"]]["book_value"]), (30, 30000.0)
		)
		self.assertEqual((rows[older["name"]]["age_months"], rows[older["name"]]["book_value"]), (72, 0.0))
		self.assertEqual(rows[older["name"]]["attention"], ["Past its expected life"])
		self.assertEqual(rows[older["name"]]["monthly_reserve"], 1000.0, "still in use, still to be replaced")
		self.assertEqual(
			listed["totals"],
			{
				"count": 3,
				"cost": 120500.0,
				"book_value": 30000.0,
				"repairs_total": 0.0,
				"monthly_reserve": 2000.0,
				"attention": 1,
			},
		)
		self.assertIn("Small gear", listed["categories"])

	# ---- keeping it running ------------------------------------------------ #
	def test_a_paid_repair_is_an_expense_tied_to_the_item(self):
		row = self._add("Treadmill", purchase_cost=60000, purchase_date=add_months(getdate(today()), -6))
		opex = self._opex()

		out = equipment.log_service(
			row["name"],
			kind="Repair",
			amount=3500,
			payment_mode="UPI",
			vendor="EQT Mechanic",
			notes="New belt",
		)

		self.assertEqual(set(out), {"item", "expense"})
		expense = frappe.get_doc("Expense", out["expense"])
		self.assertEqual(
			(expense.docstatus, expense.category, flt(expense.amount)),
			(1, equipment.REPAIRS_CATEGORY, 3500.0),
		)
		self.assertEqual(
			(expense.equipment, expense.vendor, expense.payment_mode), (row["name"], "EQT Mechanic", "UPI")
		)
		account = frappe.db.get_value("Expense Category", equipment.REPAIRS_CATEGORY, "expense_account")
		self.assertEqual(self._root_type(account), "Expense")
		self.assertEqual(self._opex() - opex, 350000)
		self.assertEqual((out["item"]["repairs_total"], out["item"]["last_service_on"]), (3500.0, today()))

		# A repair typed straight into the expense form counts exactly the same.
		typed = frappe.get_doc(
			{
				"doctype": "Expense",
				"date": add_days(getdate(today()), -1),
				"category": equipment.REPAIRS_CATEGORY,
				"amount": 500,
				"payment_mode": "Cash",
				"vendor": "EQT Electrician",
				"equipment": row["name"],
			}
		).insert(ignore_permissions=True)

		detail = equipment.equipment_detail(row["name"])
		self.assertEqual(detail["item"]["repairs_total"], 4000.0)
		self.assertEqual(
			[(h["kind"], h["amount"], h["expense"]) for h in detail["history"]],
			[("Repair", 3500.0, out["expense"]), ("Repair", 500.0, typed.name), ("Purchase", 60000.0, None)],
		)
		self.assertEqual(detail["history"][0]["notes"], "New belt")

		for kwargs in (
			{"kind": "Polish"},
			{"amount": -1},
			{"service_date": add_days(getdate(today()), 1)},
			{"amount": 10, "payment_mode": "Barter"},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(kwargs)):
				equipment.log_service(row["name"], **kwargs)

	def test_a_free_service_posts_nothing_but_moves_the_next_service_date(self):
		site = self._site()
		row = self._add(
			"Floodlight",
			branch_name=site,
			purchase_date=add_days(getdate(today()), -40),
			purchase_cost=30000,
			service_every_days=30,
		)
		self.assertEqual(
			row["next_service_on"], str(add_days(getdate(today()), -10)), "30 days after it was bought"
		)
		self.assertEqual(row["attention"], ["Service due 10 days ago"])
		due = equipment.equipment_due(branch=site)
		self.assertEqual(due["count"], 1)
		self.assertEqual(
			due["rows"][0],
			{
				"name": row["name"],
				"equipment_name": row["equipment_name"],
				"branch": site,
				"reason": "Service due",
				"on_date": str(add_days(getdate(today()), -10)),
				"days": -10,
			},
		)
		opex = self._opex()

		out = equipment.log_service(row["name"], notes="Cleaned and checked by staff")

		self.assertIsNone(out["expense"])
		self.assertEqual(frappe.db.count("Expense", {"equipment": row["name"]}), 0)
		self.assertEqual(self._opex(), opex)
		self.assertEqual(out["item"]["last_service_on"], today())
		self.assertEqual(out["item"]["next_service_on"], str(add_days(getdate(today()), 30)))
		self.assertEqual((out["item"]["attention"], out["item"]["repairs_total"]), ([], 0.0))
		self.assertEqual(equipment.equipment_due(branch=site)["count"], 0)
		history = equipment.equipment_detail(row["name"])["history"]
		self.assertEqual(
			(history[0]["kind"], history[0]["amount"], history[0]["notes"]),
			("Service", 0.0, "Cleaned and checked by staff"),
		)

		# A date given outright wins over the interval.
		given = equipment.log_service(row["name"], next_service_on=add_days(getdate(today()), 7))
		self.assertEqual(given["item"]["next_service_on"], str(add_days(getdate(today()), 7)))
		self.assertEqual(given["item"]["attention"], ["Service due in 7 days"])

	def test_a_repair_can_put_an_item_back_in_use_or_leave_it_out(self):
		row = self._add("Cable Machine", purchase_cost=90000)
		out_of_use = equipment.set_status(row["name"], "Under repair")
		self.assertEqual((out_of_use["status"], out_of_use["attention"]), ("Under repair", ["Under repair"]))
		self.assertEqual(out_of_use["monthly_reserve"], 1500.0, "still owned, still to be replaced one day")

		waiting = equipment.log_service(row["name"], kind="Repair", notes="Part ordered", back_in_use=0)
		self.assertEqual(waiting["item"]["status"], "Under repair")
		fixed = equipment.log_service(row["name"], kind="Repair", notes="Part fitted")
		self.assertEqual((fixed["item"]["status"], fixed["item"]["attention"]), ("In use", []))

	# ---- letting it go ------------------------------------------------------ #
	def test_a_sale_brings_cash_in_against_the_asset_and_is_not_income(self):
		site = self._site()
		row = self._add(
			"Spin Bike", branch_name=site, purchase_date=today(), purchase_cost=60000, record_purchase=1
		)
		till = payment_modes.paid_to_account(self.company, "Cash")
		cash, held_at_cost, in_the_till = self._cash(), self._balance(self.ledger), self._balance(till)

		sold = equipment.set_status(
			row["name"], "Sold", sale_amount=20000, payment_mode="Cash", notes="Upgraded"
		)

		self.assertEqual(
			(sold["status"], sold["retired_on"], sold["sale_amount"]), ("Sold", today(), 20000.0)
		)
		self.assertEqual((sold["book_value"], sold["monthly_reserve"], sold["attention"]), (0.0, 0.0, []))
		entry = frappe.get_doc(
			"Journal Entry", frappe.db.get_value("Equipment", row["name"], "sale_journal_entry")
		)
		self.assertEqual(entry.docstatus, 1)
		self.assertEqual(
			sorted(
				(a.account, flt(a.debit_in_account_currency), flt(a.credit_in_account_currency))
				for a in entry.accounts
			),
			sorted([(till, 20000.0, 0.0), (self.ledger, 0.0, 20000.0)]),
		)
		self.assertIn("accountant", entry.user_remark)
		self.assertEqual(self._balance(till) - in_the_till, 20000.0)
		self.assertEqual(self._balance(self.ledger) - held_at_cost, -20000.0)
		self.assertEqual(self._cash(), cash, "selling a machine is not income")

		self.assertNotIn(row["name"], [r["name"] for r in equipment.list_equipment(branch=site)["items"]])
		self.assertIn(
			row["name"],
			[r["name"] for r in equipment.list_equipment(branch=site, include_retired=1)["items"]],
		)
		history = equipment.equipment_detail(row["name"])["history"]
		self.assertEqual(
			{(h["kind"], h["amount"]) for h in history}, {("Sold", 20000.0), ("Purchase", 60000.0)}
		)
		self.assertEqual(next(h["notes"] for h in history if h["kind"] == "Sold"), "Upgraded")

		for call in (
			lambda: equipment.set_status(row["name"], "In use"),
			lambda: equipment.log_service(row["name"]),
			lambda: frappe.delete_doc("Equipment", row["name"], ignore_permissions=True),
		):
			with self.assertRaises(frappe.ValidationError):
				call()

	def test_retiring_posts_nothing_and_can_be_undone(self):
		row = self._add("Old Bench", purchase_cost=9000)
		till = payment_modes.paid_to_account(self.company, "Cash")
		in_the_till = self._balance(till)

		retired = equipment.set_status(
			row["name"], "Retired", on_date=add_days(getdate(today()), -3), notes="Frame cracked"
		)
		self.assertEqual(
			(retired["status"], retired["retired_on"]), ("Retired", str(add_days(getdate(today()), -3)))
		)
		self.assertEqual((retired["book_value"], retired["monthly_reserve"]), (0.0, 0.0))
		self.assertEqual(self._balance(till), in_the_till)
		self.assertEqual(equipment.equipment_detail(row["name"])["history"][0]["kind"], "Retired")

		back = equipment.set_status(row["name"], "In use")
		self.assertEqual((back["status"], back["retired_on"], back["book_value"]), ("In use", None, 9000.0))

		for kwargs in (
			{"status": "Scrapped"},
			{"status": "Retired", "on_date": add_days(getdate(today()), 1)},
			{"status": "Sold", "sale_amount": -5},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(kwargs)):
				equipment.set_status(row["name"], **kwargs)

		# Small gear was never on the balance sheet, so there is nothing to sell it against.
		bibs = self._add("Bibs", is_asset=0, quantity=20, purchase_cost=1000)
		with self.assertRaises(frappe.ValidationError):
			equipment.set_status(bibs["name"], "Sold", sale_amount=300)
		self.assertEqual(frappe.db.get_value("Equipment", bibs["name"], "status"), "In use")
		self.assertEqual(equipment.set_status(bibs["name"], "Sold")["status"], "Sold")

	# ---- reminders ---------------------------------------------------------- #
	def test_what_is_due_covers_services_and_warranties_in_the_next_fortnight(self):
		site = self._site()
		day = getdate(today())
		overdue = self._add(
			"Generator", branch_name=site, service_every_days=90, next_service_on=add_days(day, -2)
		)
		soon = self._add(
			"Compressor", branch_name=site, warranty_until=add_days(day, 5), next_service_on=add_days(day, 30)
		)
		self._add("Lapsed", branch_name=site, warranty_until=add_days(day, -5))
		retired = self._add("Scrapped", branch_name=site, next_service_on=add_days(day, -9))
		equipment.set_status(retired["name"], "Retired")

		due = equipment.equipment_due(branch=site)
		self.assertEqual(
			[(r["name"], r["reason"], r["days"]) for r in due["rows"]],
			[(overdue["name"], "Service due", -2), (soon["name"], "Warranty ends", 5)],
		)
		self.assertEqual(due["count"], 2)
		rows = {r["name"]: r for r in equipment.list_equipment(branch=site)["items"]}
		self.assertEqual(rows[overdue["name"]]["attention"], ["Service due 2 days ago"])
		self.assertEqual(rows[soon["name"]]["attention"], ["Warranty ends in 5 days"])

	def test_the_daily_reminder_is_sent_once_and_can_be_switched_off(self):
		self._add("Generator", next_service_on=add_days(getdate(today()), -1))

		frappe.db.set_single_value("Business Settings", "equipment_reminders_enabled", 0)
		self.assertIsNone(equipment.notify_equipment_due())

		frappe.db.set_single_value("Business Settings", "equipment_reminders_enabled", 1)
		first = equipment.notify_equipment_due()
		self.assertGreaterEqual(first["due"], 1)
		self.assertEqual(equipment.notify_equipment_due()["notified"], 0, "one digest a day, not one per run")

		# Never saved at all still means on.
		frappe.db.delete("Singles", {"doctype": "Business Settings", "field": "equipment_reminders_enabled"})
		self.assertTrue(equipment._reminders_enabled())

	# ---- who may do what, and where ---------------------------------------- #
	def test_the_desk_logs_a_service_but_buying_and_selling_are_the_owners(self):
		row = self._add("Treadmill", purchase_cost=60000)

		frappe.set_user(STAFF_USER)
		self.assertIn(row["name"], [r["name"] for r in equipment.list_equipment()["items"]])
		self.assertEqual(equipment.equipment_detail(row["name"])["item"]["name"], row["name"])
		self.assertIsInstance(equipment.equipment_due()["rows"], list)
		serviced = equipment.log_service(row["name"], amount=200, vendor="EQT Mechanic")
		self.assertTrue(serviced["expense"], "the desk may pay the mechanic")
		for call in (
			lambda: equipment.save_equipment("EQT Staff Purchase", purchase_cost=10),
			lambda: equipment.save_equipment(name=row["name"], equipment_name="EQT Renamed"),
			lambda: equipment.set_status(row["name"], "Sold", sale_amount=1),
			lambda: equipment.set_status(row["name"], "Under repair"),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

		frappe.set_user(VISITOR_USER)
		for call in (
			lambda: equipment.list_equipment(),
			lambda: equipment.equipment_detail(row["name"]),
			lambda: equipment.equipment_due(),
			lambda: equipment.log_service(row["name"]),
			lambda: equipment.save_equipment("EQT Visitor Purchase"),
			lambda: equipment.set_status(row["name"], "Retired"),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_equipment_follows_the_branch(self):
		site = self._site()
		there = self._add("Site Mower", branch_name=site, next_service_on=add_days(getdate(today()), -1))
		here = self._add("Home Mower", next_service_on=add_days(getdate(today()), -1))
		self.assertEqual(here["branch"], self.home, "no branch named: the default one")
		self.assertEqual([r["name"] for r in equipment.list_equipment(branch=site)["items"]], [there["name"]])

		# An item that belongs to a turf is wherever the turf is.
		turf = frappe.get_doc(
			{
				"doctype": "Facility",
				"facility_name": f"EQT Turf {frappe.generate_hash(length=5)}",
				"rate_per_hour": 1000,
				"branch": site,
			}
		).insert(ignore_permissions=True)
		goal = self._add("Goal Post", facility=turf.name)
		self.assertEqual((goal["facility"], goal["branch"]), (turf.name, site))

		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": MANAGER_USER,
				"allow": "Business Branch",
				"for_value": site,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(MANAGER_USER)
		seen = [r["name"] for r in equipment.list_equipment()["items"]]
		self.assertIn(there["name"], seen)
		self.assertNotIn(here["name"], seen)
		self.assertEqual({r["name"] for r in equipment.equipment_due()["rows"]}, {there["name"]})
		self.assertEqual(equipment.log_service(there["name"])["item"]["branch"], site)
		for call in (
			lambda: equipment.equipment_detail(here["name"]),
			lambda: equipment.log_service(here["name"]),
			lambda: equipment.list_equipment(branch=self.home),
			lambda: equipment.equipment_due(branch=self.home),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
