# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Stage 11.5: the owner-app's financial reports are ERPNext's own, flattened."""

import frappe
from erpnext.accounts.report.financial_statements import get_cost_centers_with_children
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, get_first_day, get_last_day, today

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
				self.assertGreaterEqual(moved, 900.0)
				self.assertEqual(rows[-1]["section"], "Net Change in Cash")
				self.assertEqual(rows[-1][key], flt(moved, 2))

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
