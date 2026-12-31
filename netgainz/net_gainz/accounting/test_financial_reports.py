# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Stage 11.5: the owner-app's financial reports are ERPNext's own, flattened."""

import frappe
from erpnext.accounts.report.financial_statements import get_cost_centers_with_children
from erpnext.accounts.utils import get_fiscal_year, get_fiscal_years
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.accounting import branch
from netgainz.net_gainz.accounting import financial_reports as fr

DESK = "fr-desk@example.com"
OWNER = "fr-owner@example.com"
BOOKS = "fr-accountant@example.com"


class TestFinancialReports(FrappeTestCase):
	def setUp(self):
		fx.clear_billing_data()
		fx.ensure_cash_account()
		permissions.ensure_roles()
		for user, role in (
			(DESK, permissions.GYM_STAFF),
			(OWNER, permissions.GYM_OWNER),
			(BOOKS, permissions.ACCOUNTANT),
		):
			if not frappe.db.exists("User", user):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": user,
						"first_name": user.split("@")[0],
						"send_welcome_email": 0,
						"roles": [{"role": role}],
					}
				).insert(ignore_permissions=True)
		self.addCleanup(frappe.set_user, "Administrator")
		self.start, self.end = str(get_first_day(today())), str(get_last_day(today()))

	def test_every_report_runs_and_flattens(self):
		fx.enrol_and_collect("FR Income", amount=1500.0)
		for key in fr.REPORTS:
			with self.subTest(report=key):
				data = fr.get_financial_report(key, self.start, self.end, "Monthly")
				self.assertTrue(data["columns"])
				self.assertTrue(all("_indent" in r for r in data["rows"]))

		pnl = fr.get_financial_report("profit_and_loss", self.start, self.end, "Monthly")
		income = next(r for r in pnl["rows"] if r["account"] == "Income")
		self.assertGreaterEqual(income["total"], 1500.0)

	def test_the_accountant_pack_is_an_excel_file(self):
		fr.accountant_pack(self.start, self.end)
		self.assertEqual(frappe.response["type"], "binary")
		self.assertTrue(frappe.response["filecontent"].startswith(b"PK"))  # xlsx is a zip

	def test_a_real_login_opens_every_report(self):
		"""Signed in as themselves: Administrator is let into reports that they are not."""
		fx.enrol_and_collect("FR Real", amount=700.0)
		for user in (OWNER, BOOKS):
			frappe.set_user(user)
			for key in fr.REPORTS:
				with self.subTest(user=user, report=key):
					self.assertTrue(fr.get_financial_report(key, self.start, self.end, "Monthly")["columns"])
					self.assertEqual(frappe.session.user, user)
			fr.accountant_pack(self.start, self.end)
			self.assertTrue(frappe.response["filecontent"].startswith(b"PK"))

	def test_the_cash_flow_ends_on_the_money_that_moved_for_one_branch_or_all(self):
		fx.enrol_and_collect("FR Branch", amount=900.0)
		company = branch._company()
		main = branch.ensure_main_branch(company)
		for name in (None, main):
			with self.subTest(branch=name):
				rows = fr.get_financial_report("cash_flow", self.start, self.end, "Yearly", name)["rows"]
				key = next(k for k in rows[-1] if k != "section" and not k.startswith("_"))
				of_branch, centers = "", None
				if name:
					of_branch = "AND g.cost_center IN %(centers)s"
					centers = get_cost_centers_with_children(branch.scope_cost_centers([name]))
				moved = frappe.db.sql(
					f"""SELECT SUM(g.debit - g.credit) FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
					WHERE g.company = %(company)s AND a.account_type IN ('Cash', 'Bank')
					AND g.posting_date BETWEEN %(start)s AND %(end)s {of_branch}""",
					{"company": company, "start": self.start, "end": self.end, "centers": centers},
				)[0][0]
				self.assertTrue(moved)
				self.assertEqual(rows[-1]["section"], "Net Change in Cash")
				self.assertEqual(rows[-1][key], flt(moved, 2))

	def _year_before(self):
		"""The day this financial year began, with a year before it for entries to fall in."""
		company = branch._company()
		began = get_fiscal_year(today(), company=company)[1]
		if not get_fiscal_years(add_days(began, -1), company=company, boolean=True):
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": f"FR before {began}",
					"year_start_date": add_months(began, -12),
					"year_end_date": add_days(began, -1),
					"companies": [{"company": company}],
				}
			).insert()
		return began

	def _earn(self, amount, on, center):
		company = branch._company()
		account = lambda **of: frappe.db.get_value(  # noqa: E731
			"Account", {"company": company, "is_group": 0, "disabled": 0, **of}
		)
		frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": on,
				"accounts": [
					{
						"account": account(account_type="Cash"),
						"debit_in_account_currency": amount,
						"cost_center": center,
					},
					{
						"account": account(root_type="Income"),
						"credit_in_account_currency": amount,
						"cost_center": center,
					},
				],
			}
		).submit()

	def test_a_column_that_runs_past_a_year_end_counts_the_profit_of_both_years(self):
		"""ERPNext's cash flow gives it only the profit of the year it ends in."""
		began = self._year_before()
		fx.enrol_and_collect("FR Year", amount=800.0)
		main = branch.ensure_main_branch(branch._company())
		center = branch.scope_cost_centers([main])[0]

		def lines(report, *asked):
			data = fr.get_financial_report(report, *asked)
			name = data["columns"][0]["fieldname"]
			figures = [c["fieldname"] for c in data["columns"][1:]]
			return {row[name]: [flt(row[f], 2) for f in figures] for row in data["rows"] if row[name]}

		for asked in (
			(add_days(began, -10), self.end, "Yearly", None),
			(add_days(began, -10), self.end, "Yearly", main),
			(add_months(began, -2), self.end, "Quarterly", None),
			# Nothing is earned here in the later year.
			(add_days(began, -10), began, "Yearly", None),
		):
			with self.subTest(asked=asked):
				before = lines("cash_flow", *asked)
				self._earn(640, add_days(began, -5), center)
				after = lines("cash_flow", *asked)
				rose = {
					name: flt(after[name][0] - before.get(name, [0])[0], 2)
					for name in after
					if after[name][0] != before.get(name, [0])[0]
				}
				self.assertEqual(
					rose,
					{"Profit for the year": 640, "Net Cash from Operations": 640, "Net Change in Cash": 640},
				)
				self.assertEqual(
					after["Profit for the year"], lines("profit_and_loss", *asked)["Profit for the year"]
				)

	def test_days_overdue_stop_on_the_day_asked_for_and_never_run_past_today(self):
		joined = add_days(today(), -50)
		member = fx.enrol("FR Late", amount=1200.0, date_of_joining=joined, plan_type="Custom", duration=365)
		invoice = member.current_sales_invoice
		self.assertEqual(str(frappe.db.get_value("Sales Invoice", invoice, "due_date")), joined)
		for vertical in ("Gym", "Sports Turf"):
			frappe.db.set_single_value("Business Settings", "vertical", vertical)
			for on, group in (
				(add_days(joined, 10), "range1"),
				(add_days(joined, 40), "range2"),
				(today(), "range2"),
				# The screen opens on the end of the month, which is still to come.
				(add_days(today(), 45), "range2"),
			):
				with self.subTest(vertical=vertical, on=on):
					rows = fr.get_financial_report("receivables", self.start, on)["rows"]
					row = next(r for r in rows if r["voucher_no"] == invoice)
					self.assertEqual(
						[f"range{n}" for n in range(1, 6) if row[f"range{n}"]], [group], row["outstanding"]
					)

	def test_the_books_are_the_owners(self):
		frappe.set_user(DESK)
		with self.assertRaises(frappe.PermissionError):
			fr.get_financial_report("profit_and_loss", self.start, self.end)
		with self.assertRaises(frappe.PermissionError):
			fr.accountant_pack(self.start, self.end)

	def test_a_book_with_no_such_account_is_empty_not_the_whole_ledger(self):
		fx.enrol_and_collect("FR Book", amount=500.0)
		for acc in frappe.get_all("Account", filters={"account_type": "Bank", "is_group": 0}, pluck="name"):
			frappe.db.set_value("Account", acc, "account_type", "")
		data = fr.get_financial_report("bank_book", self.start, self.end)
		self.assertEqual(data["rows"], [], "no bank account -> an empty Bank Book, not the whole ledger")
