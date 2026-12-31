# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""The accounts as the owner of a goods business reads them.

Pinned: every total is what the ledger says; the entries behind an amount add up to it; the
balance sheet balances with opening stock and with a year that was never closed; receivables
are aged on the day asked for; what the Reports page says is what the screen it opens says;
only the owner and the accountant see any of it.

Figures are checked against the ledger or as a before / after difference, because the test
company has entries of its own.
"""

import frappe
from erpnext.accounts.utils import get_fiscal_year, get_fiscal_years
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, set_request, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, financial_reports, statements
from netgainz.net_gainz.operations import goods, opening, orders, parties, purchases, returns
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER, OrderCase

SALES_USER = "stm-sales@example.com"
BUYER_USER = "stm-purchases@example.com"
BOOKS_USER = "stm-accountant@example.com"


class TestStatements(OrderCase):
	def setUp(self):
		super().setUp()
		permissions.apply_permission_matrix()
		self._user(SALES_USER, permissions.SALES)
		self._user(BUYER_USER, permissions.PURCHASES)
		self._user(BOOKS_USER, permissions.ACCOUNTANT)
		self.start, self.end = str(get_first_day(today())), str(get_last_day(today()))
		self._bill(qty=50)
		frappe.set_user(OWNER_USER)

	# ---- helpers ----------------------------------------------------------- #
	def _ledger(self, where, *values):
		"""Debit less credit of the ledger lines that match, without the closing of a year: a test
		here enters one on the last day of it, which may fall in this month."""
		found = frappe.db.sql(
			f"""SELECT SUM(g.debit - g.credit) FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
			WHERE g.is_cancelled = 0 AND g.voucher_type != 'Period Closing Voucher'
			AND g.company = %s AND {where}""",
			(self.company, *values),
		)
		return flt(found[0][0], 2)

	def _spend(self, amount, vendor=None, date=None, category="STM Rent"):
		frappe.set_user("Administrator")
		if not frappe.db.exists("Expense Category", category):
			frappe.get_doc({"doctype": "Expense Category", "category_name": category}).insert()
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 1)
		doc = frappe.get_doc(
			{
				"doctype": "Expense",
				"date": date or today(),
				"category": category,
				"amount": amount,
				"payment_mode": "Cash",
				"vendor": vendor,
			}
		).insert()
		frappe.set_user(OWNER_USER)
		self.assertTrue(doc.journal_entry)
		return doc

	def _customer(self, name):
		with billing._as_engine():
			return orders._customer(name)

	def _year(self, start, end):
		"""A financial year for these dates, made when there is none."""
		if not get_fiscal_years(start, company=self.company, boolean=True):
			frappe.set_user("Administrator")
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": f"S{start} {self.tag}",
					"year_start_date": start,
					"year_end_date": end,
					"is_short_year": 1,
					"companies": [{"company": self.company}],
				}
			).insert()
			frappe.set_user(OWNER_USER)

	def _busy(self):
		order = orders.deliver(self._order(qty=4)["name"], 0)
		returns.take_back(order["name"], [{"line": order["items"][0]["line"], "qty": 1}])
		purchases.add_bill(
			self.supplier,
			[{"goods_item": f"STM Boxes {self.tag}", "qty": 10, "unit_cost": 90, "not_for_sale": 1}],
			frappe.generate_hash(length=8),
			new_items={"gst_rate": 18, "gst_hsn_code": self._hsn(), "unit": "Nos"},
		)
		goods.set_count(self.backdrop, 40)
		return order, self._spend(1200, vendor=f"STM Landlord {self.tag}")

	def _hsn(self):
		return frappe.db.get_value("GST HSN Code", {"name": ["like", "6702%"]})

	# ---- Profit & Loss ----------------------------------------------------- #
	def test_sales_down_to_net_profit(self):
		before = statements.profit_and_loss(self.start, self.end)["totals"]
		self._busy()
		data = statements.profit_and_loss(self.start, self.end)
		rose = {key: flt(data["totals"][key][0] - before[key][0], 2) for key in before}
		# 3 sold at 3,000 that cost 2,000; 900 of boxes; 47 on the shelf counted as 40.
		self.assertEqual(rose["sales"], 9000)
		self.assertEqual(rose["cost"], 6000 + 900 + 14000)
		self.assertEqual(rose["expenses"], 1200)
		self.assertEqual(rose["gross"], 9000 - 20900)
		self.assertEqual(rose["net"], 9000 - 20900 - 1200)
		self.assertTrue(data["has_unstocked"])
		self.assertEqual(
			data["totals"]["net"][0],
			-self._ledger(
				"a.root_type IN ('Income', 'Expense') AND g.posting_date BETWEEN %s AND %s",
				self.start,
				self.end,
			),
		)
		for group in ("sales", "cost", "other_income", "expenses"):
			of = [a["amounts"][0] for a in data["accounts"] if a["group"] == group]
			self.assertEqual(flt(sum(of), 2), data["totals"][group][0], group)

	def test_the_month_before_is_beside_it(self):
		self._spend(700, date=add_days(self.start, -1))
		data = statements.profit_and_loss(self.start, today(), compare=1)
		self.assertEqual(
			data["periods"],
			[
				{"start": self.start, "end": today()},
				{"start": str(add_months(self.start, -1)), "end": str(add_days(self.start, -1))},
			],
		)
		for n, period in enumerate(data["periods"]):
			alone = statements.profit_and_loss(period["start"], period["end"])["totals"]
			self.assertEqual(
				{k: v[n] for k, v in data["totals"].items()}, {k: v[0] for k, v in alone.items()}
			)
		self.assertGreaterEqual(data["totals"]["expenses"][1], 700)

	def test_the_first_month_of_the_accounts_has_nothing_beside_it(self):
		first = str(frappe.db.get_value("Fiscal Year", {}, "year_start_date", order_by="year_start_date asc"))
		data = statements.profit_and_loss(first, str(get_last_day(first)), compare=1)
		self.assertEqual(len(data["periods"]), 1)
		self.assertEqual(len(data["totals"]["net"]), 1)

	# ---- the entries behind an amount --------------------------------------- #
	def test_entries_add_up_to_the_amount_they_open_from(self):
		order, expense = self._busy()
		self._spend(700, date=add_days(self.start, -1))
		data = statements.profit_and_loss(self.start, self.end, compare=1)
		self.assertTrue(data["accounts"])
		seen = {}
		for line in data["accounts"]:
			behind = statements.entries(line["id"], data["periods"][1]["start"], self.end)
			self.assertEqual(behind["account"], line["account"])
			self.assertEqual(behind["without_gst"], line["group"] in ("sales", "cost", "other_income"))
			months = {m["month"]: m for m in behind["months"]}
			for n, period in enumerate(data["periods"]):
				month = months.get(period["start"][:7], {"total": 0, "rows": []})
				self.assertEqual(month["total"], line["amounts"][n], (line["account"], n))
				self.assertEqual(flt(sum(r["amount"] for r in month["rows"]), 2), month["total"])
				for row in month["rows"]:
					seen.setdefault(row["href"], []).append(
						(line["group"], row["type"], row["who"], row["amount"])
					)
		who = frappe.db.get_value("Customer Order", order["name"], "customer_name")
		self.assertCountEqual(
			seen[f"/bills/{order['name']}"],
			[
				("sales", "Sales Invoice", who, 12000),
				("sales", "Credit note", who, -3000),
				("cost", "Sales Invoice", who, 8000),
				("cost", "Credit note", who, -2000),
			],
		)
		self.assertEqual(
			seen[f"/expenses/{expense.name}"], [("expenses", "Expense", f"STM Landlord {self.tag}", 1200)]
		)

	def test_closing_the_year_is_not_an_entry(self):
		"""It empties every income and expense account into capital on the last day."""
		self._spend(1200)
		year = get_fiscal_year(today(), company=self.company)
		rent = next(
			a
			for a in statements.profit_and_loss(self.start, self.end)["accounts"]
			if a["account"] == "STM Rent"
		)
		before = statements.entries(rent["id"], str(year[1]), str(year[2]))
		frappe.set_user("Administrator")
		frappe.get_doc(
			{
				"doctype": "GL Entry",
				"company": self.company,
				"posting_date": year[2],
				"account": rent["id"],
				"credit": 1200,
				"credit_in_account_currency": 1200,
				"voucher_type": "Period Closing Voucher",
				"voucher_no": f"PCV-{self.tag}",
				"against": "Capital",
				"cost_center": frappe.db.get_value("Company", self.company, "cost_center"),
				"is_cancelled": 0,
			}
		).db_insert()
		frappe.set_user(OWNER_USER)
		self.assertEqual(statements.entries(rent["id"], str(year[1]), str(year[2])), before)

	def test_only_an_account_of_the_profit_and_loss_can_be_opened(self):
		group = frappe.db.get_value(
			"Account", {"company": self.company, "root_type": "Expense", "is_group": 1}
		)
		cash = frappe.db.get_value(
			"Account", {"company": self.company, "account_type": "Cash", "is_group": 0}
		)
		for wrong in ("", None, "No such account", group, cash, ["in", [cash]]):
			self._refused("Select an amount", statements.entries, wrong, self.start, self.end)

	# ---- Balance Sheet ------------------------------------------------------ #
	def _balances(self, on=None):
		data = statements.balance_sheet(on)
		self.assertEqual(data["total_assets"], data["total_both"], "both sides are the same")
		for key, total in (("assets", "total_assets"), ("liabilities", "total_liabilities")):
			self.assertEqual(flt(sum(line["amount"] for line in data[key]), 2), data[total])
		return data

	def _earned_by(self, on):
		return -self._ledger("a.root_type IN ('Income', 'Expense') AND g.posting_date <= %s", on)

	def test_the_balance_sheet_balances(self):
		before, earned = self._balances(self.end), self._earned_by(self.end)
		self._busy()
		data = self._balances(self.end)
		self.assertEqual(
			data["total_assets"],
			self._ledger(
				"a.root_type = 'Asset' AND IFNULL(a.account_type, '') != 'Temporary' AND g.posting_date <= %s",
				self.end,
			),
		)
		self.assertEqual(
			flt(data["profit"] - before["profit"], 2), flt(self._earned_by(self.end) - earned, 2)
		)

	def test_opening_stock_is_the_owners_not_a_negative_asset(self):
		before = self._balances(self.end)
		item = self._goods("Counted In", 500)
		goods.set_count(item, 10, 250)
		after = self._balances(self.end)
		held = lambda data: sum(x["amount"] for x in data["capital"] if x["account"] == "Temporary Opening")  # noqa: E731
		self.assertEqual(flt(after["total_assets"] - before["total_assets"], 2), 2500)
		self.assertEqual(flt(held(after) - held(before), 2), 2500)
		self.assertTrue(after["has_opening"])
		self.assertFalse([x for x in after["assets"] if x["account"] == "Temporary Opening"])

	def test_the_balance_sheet_runs_on_past_a_year_that_was_not_closed(self):
		self._busy()
		year_end = get_fiscal_year(today(), company=self.company)[2]
		self._year(add_days(year_end, 1), add_months(year_end, 3))
		last, first = self._balances(str(year_end)), self._balances(str(add_days(year_end, 1)))
		self.assertTrue(last["profit"])
		self.assertEqual(first, last, "nothing was entered in the new year")

	# ---- Cash Flow ----------------------------------------------------------- #
	def test_the_cash_flow_runs_from_opening_to_closing(self):
		self._busy()
		money = "a.account_type IN ('Cash', 'Bank') AND g.posting_date "
		data = statements.cash_flow(self.start, self.end)
		self.assertEqual(data["opening"], self._ledger(money + "< %s", self.start))
		self.assertEqual(data["closing"], self._ledger(money + "<= %s", self.end))
		lines = {line["line"]: line["amount"] for line in data["lines"]}
		self.assertEqual(flt(sum(lines.values()), 2), data["net"])
		self.assertEqual(
			lines["Profit for the year"],
			statements.profit_and_loss(self.start, self.end)["totals"]["net"][0],
		)

	def test_the_cash_flow_counts_profit_on_both_sides_of_a_new_year(self):
		"""ERPNext gives one long period only the profit of the year it ends in."""
		new_year = get_fiscal_year(today(), company=self.company)[1]
		start = str(add_days(new_year, -10))
		self._year(start, add_days(new_year, -1))
		entry = frappe.copy_doc(frappe.get_doc("Journal Entry", self._spend(700).journal_entry))
		entry.posting_date = add_days(new_year, -5)
		entry.flags.ignore_permissions = True
		entry.submit()
		lines = {line["line"]: line["amount"] for line in statements.cash_flow(start, self.end)["lines"]}
		net = lambda a, b: statements.profit_and_loss(a, b)["totals"]["net"][0]  # noqa: E731
		self.assertEqual(lines["Profit for the year"], net(start, self.end))
		self.assertNotEqual(net(start, self.end), net(str(new_year), self.end))

	def test_what_the_owner_took_or_brought_in_is_not_mixed_with_gst(self):
		def lines():
			return {
				line["line"]: line["amount"] for line in statements.cash_flow(self.start, self.end)["lines"]
			}

		before = lines()
		goods.set_count(self._goods("Counted In", 500), 10, 250)
		frappe.set_user("Administrator")
		category = frappe.get_doc(
			{
				"doctype": "Expense Category",
				"category_name": f"STM Mine {self.tag}",
				"pf_bucket": "Owner's Pay",
			}
		).insert()
		self._spend(400, category=category.name)
		after = lines()
		rose = {key: flt(after.get(key, 0) - before.get(key, 0), 2) for key in {*before, *after}}
		# Stock counted in and the capital it came from: both, or neither on a newer ERPNext.
		counted_in = (rose.pop("Net Change in Inventory", 0), rose.pop("Temporary Opening", 0))
		self.assertIn(counted_in, ((-2500, 2500), (0, 0)))
		self.assertEqual(
			{key: amount for key, amount in rose.items() if amount}, {"Net Change in Equity": -400}
		)

	# ---- Receivables by age -------------------------------------------------- #
	def test_receivables_are_aged_on_the_day_asked_for(self):
		who = self._customer(f"STM Owes {self.tag}")
		old = str(add_days(self.start, -40))
		opening.add("customer", who, 1000, date=old, number=f"OLD-{self.tag}")

		def ours(on):
			data = statements.receivables(on)
			self.assertEqual(flt(sum(a["amount"] for a in data["ages"]), 2), data["total"])
			self.assertEqual(flt(data["total"] - data["held"], 2), data["net"])
			return next(r for r in data["unpaid"] if r["customer"] == who)

		due = frappe.db.get_value("Sales Invoice", {"customer": who}, "due_date")
		self.assertEqual(ours(str(add_days(due, 10)))["overdue"], 10)
		self.assertEqual(ours(str(add_days(due, 31)))["overdue"], 31)
		self.assertEqual(ours(str(due))["overdue"], 0)
		self.assertEqual(ours(str(due))["number"], f"OLD-{self.tag}")
		first = lambda on, up_to: next(  # noqa: E731
			(a["amount"] for a in statements.receivables(on)["ages"] if a["up_to"] == up_to), 0
		)
		self.assertGreaterEqual(first(str(add_days(due, 30)), 30), 1000)
		self.assertGreaterEqual(first(str(add_days(due, 31)), 60), 1000)

	def test_a_balance_older_than_the_accounts_keeps_its_own_date(self):
		who = self._customer(f"STM Old {self.tag}")
		first = frappe.db.get_value("Fiscal Year", {}, "year_start_date", order_by="year_start_date asc")
		opening.add("customer", who, 1000, date=str(add_days(first, -30)))
		row = next(
			r for r in statements.receivables(str(add_days(first, 5)))["unpaid"] if r["customer"] == who
		)
		self.assertEqual((row["due"], row["overdue"]), (str(add_days(first, -30)), 35))

	def test_an_advance_is_apart_from_what_is_owed(self):
		before = statements.receivables()
		self._order(qty=1, advance=500, customer=f"STM Ahead {self.tag}")
		after = statements.receivables()
		self.assertEqual(after["total"], before["total"])
		self.assertEqual(flt(after["held"] - before["held"], 2), 500)
		ours = next(c for c in after["credits"] if c["customer_name"] == f"STM Ahead {self.tag}")
		self.assertEqual((ours["amount"], ours["advance"], ours["date"]), (500, True, today()))

	def test_the_file_counts_days_as_the_screen_does(self):
		"""On a day still to come too, where the other kinds of business stop at today."""
		frappe.db.set_single_value("Business Settings", "vertical", "Event Props")
		who = self._customer(f"STM File {self.tag}")
		opening.add("customer", who, 1000, date=str(add_days(today(), -50)))
		due = frappe.db.get_value("Sales Invoice", {"customer": who}, "due_date")
		for on, group in ((add_days(due, 10), "range1"), (add_days(today(), 45), "range4")):
			row = next(
				r
				for r in financial_reports.build("receivables", self.start, str(on))["rows"]
				if r["party"] == who
			)
			self.assertEqual([f"range{n}" for n in range(1, 6) if row[f"range{n}"]], [group])

	# ---- the Reports page ----------------------------------------------------- #
	def test_the_reports_page_says_what_each_screen_says(self):
		# The test company also has a gym's invoices, which are not on these screens.
		others = flt(statements.receivables()["total"] - statements.overview()["receivables"]["amount"], 2)
		self._busy()
		self._order(qty=1, advance=500)
		page, home = statements.overview(), parties.home()
		self.assertEqual(page["profit"], statements.profit_and_loss(self.start, today(), compare=1))
		self.assertEqual(page["receivables"]["amount"], flt(statements.receivables()["total"] - others, 2))
		self.assertEqual(
			(page["receivables"]["amount"], page["receivables"]["customers"]),
			(home["collect"]["amount"], home["collect"]["people"]),
		)
		self.assertEqual(
			(page["payables"]["amount"], page["payables"]["bills"]),
			(home["pay"]["amount"], home["pay"]["bills"]),
		)
		for book in ("cash", "bank"):
			rows = financial_reports.build(f"{book}_book", self.start, today())["rows"]
			closing = next((r["balance"] for r in rows if str(r["account"]).startswith("Closing")), 0)
			self.assertEqual(page[book], flt(closing, 2), book)
		self.assertEqual(page["stock"], goods.list_goods()["stock_value"])

	# ---- who sees it ----------------------------------------------------------- #
	def test_only_the_owner_and_the_accountant(self):
		self._spend(100)
		rent = next(
			a["id"]
			for a in statements.profit_and_loss(self.start, self.end)["accounts"]
			if a["account"] == "STM Rent"
		)
		reads = {
			"overview": (),
			"profit_and_loss": (self.start, self.end, 1),
			"balance_sheet": (),
			"cash_flow": (self.start, self.end),
			"receivables": (),
			"entries": (rent, self.start, self.end),
		}

		def asks(user, method, verb="GET"):
			frappe.set_user(user)
			set_request(method=verb, path=f"/api/method/netgainz.net_gainz.accounting.statements.{method}")
			try:
				permissions.confine_staff()
				return True
			except frappe.PermissionError:
				return False

		self.addCleanup(setattr, frappe.local, "request", None)
		for method, args in reads.items():
			fn = getattr(statements, method)
			for user in (OWNER_USER, BOOKS_USER):
				with self.subTest(user=user, method=method):
					frappe.set_user(user)
					fn(*args)
					self.assertEqual(frappe.session.user, user)
					self.assertTrue(asks(user, method))
			for user in (SALES_USER, BUYER_USER, STAFF_USER):
				with self.subTest(user=user, method=method):
					frappe.set_user(user)
					with self.assertRaises(frappe.PermissionError):
						fn(*args)
			for user in (SALES_USER, BUYER_USER):
				self.assertFalse(asks(user, method), method)
			self.assertFalse(asks(BOOKS_USER, method, "POST"), method)
