# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""GST for a month.

Pinned: the month's totals are what the ledger says, through a discount, a return, a
corrected invoice and an out-of-state sale; every invoice is in the section the return wants
it in and opens the sale behind it; an opening balance is no sale; a supplier's bill counts
when it was entered; the files carry the same figures; only the owner and the accountant see
any of it.

Figures are a before / after difference, because the test company has invoices of its own.
"""

import io
import json

import frappe
from erpnext.accounts.utils import get_fiscal_year, get_fiscal_years
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, set_request, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import financial_reports, gst_report
from netgainz.net_gainz.operations import bills, opening, orders, parties, purchases, returns
from netgainz.net_gainz.operations.test_bills import PLACES
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER, OrderCase, _gstin

SALES_USER = "gst-sales@example.com"
BUYER_USER = "gst-purchases@example.com"
BOOKS_USER = "gst-accountant@example.com"
KEYS = ("taxable", "cgst", "sgst", "igst")
METHODS = (gst_report.month, gst_report.excel, gst_report.portal_file)


class TestGstReport(OrderCase):
	def setUp(self):
		super().setUp()
		permissions.apply_permission_matrix()
		self._user(SALES_USER, permissions.SALES)
		self._user(BUYER_USER, permissions.PURCHASES)
		self._user(BOOKS_USER, permissions.ACCOUNTANT)
		self.this_month = today()[:7]
		self.home = self.gstin[:2]
		self.away = "33" if self.home == "29" else "29"
		self._bill(qty=50)
		frappe.set_user(OWNER_USER)

	def _sell(self, who, qty=1, registered_in=None, **kw):
		if registered_in:
			kw.update(gstin=_gstin(registered_in), address=PLACES[registered_in])
		line = [{"goods_item": self.backdrop, "qty": qty, "rate": 3000}]
		return bills.create_bill(f"GSTT {who} {self.tag}", line, 0, "Cash", **kw)

	def _month(self):
		return gst_report.month(self.this_month)

	def _since(self, before, side):
		after = self._month()[f"{side}_total"]
		return tuple(flt(after[k] - before[f"{side}_total"][k], 2) for k in KEYS)

	def _ledger(self, side):
		"""``(cgst, sgst, igst)`` this month's ledger holds from invoices, or from bills."""
		from india_compliance.gst_india.utils import get_gst_accounts_by_type

		accounts = get_gst_accounts_by_type(self.company, "Output" if side == "sales" else "Input")
		return tuple(
			flt(
				frappe.db.sql(
					"""SELECT SUM(credit - debit) FROM `tabGL Entry` WHERE is_cancelled = 0 AND account = %s
					AND voucher_type = %s AND posting_date BETWEEN %s AND %s""",
					(
						accounts[f"{tax}_account"],
						"Sales Invoice" if side == "sales" else "Purchase Invoice",
						get_first_day(today()),
						get_last_day(today()),
					),
				)[0][0]
				or 0.0,
				2,
			)
			* (1 if side == "sales" else -1)
			for tax in gst_report.TAXES
		)

	def _find(self, number):
		return [row for row in self._month()["sales"] if row["number"] == number]

	# ---- the month adds up ------------------------------------------------- #
	def test_a_busy_month_matches_the_ledger(self):
		before = self._month()
		books = self._ledger("sales"), self._ledger("purchases")

		walk_up = self._sell("Counter", qty=2, discount=600)
		near = self._sell("Near", qty=4, registered_in=self.home)
		far = self._sell("Far", qty=2, registered_in=self.away)
		returns.take_back(near["name"], [{"line": near["items"][0]["line"], "qty": 1}])
		returns.take_back(self._sell("Changed Mind")["name"])
		wrong = self._sell("Wrong Price", registered_in=self.home)
		fixed = bills.correct_bill(
			wrong["name"], [{"goods_item": self.backdrop, "qty": 1, "rate": 2500}], "Wrong price"
		)

		# 5,400 counter + 12,000 less 3,000 near + 6,000 far + 2,500 put right.
		self.assertEqual(self._since(before, "sales"), (22900, 1521, 1521, 1080))
		now = self._ledger("sales")
		self.assertEqual(
			self._since(before, "sales")[1:], tuple(flt(a - b, 2) for a, b in zip(now, books[0], strict=True))
		)

		rows = {row["number"]: row for row in self._month()["sales"]}
		self.assertEqual(rows[walk_up["bill_no"]]["section"], "unregistered")
		self.assertEqual(rows[walk_up["bill_no"]]["taxable"], 5400)
		for sale in (near, far, wrong, fixed):
			self.assertEqual(rows[sale["bill_no"]]["section"], "registered")
			self.assertEqual(rows[sale["bill_no"]]["order"], sale["name"])
		self.assertEqual((rows[far["bill_no"]]["cgst"], rows[far["bill_no"]]["igst"]), (0, 1080))
		note = rows[orders.get_order(near["name"])["notes"][0]["name"]]
		self.assertEqual((note["section"], note["taxable"], note["cgst"]), ("credit_notes", -3000, -270))
		self.assertEqual((note["credit_note"], note["order"]), (True, near["name"]))

		# The HSN summary is the same sales, cut another way.
		month = self._month()
		for key in KEYS:
			self.assertAlmostEqual(sum(h[key] for h in month["hsn"]), month["sales_total"][key], 2)

	def test_a_return_without_a_gst_number_comes_off_the_sales(self):
		"""The return lists credit notes only for customers with a GST number."""
		sale = self._sell("Plain")
		returns.take_back(sale["name"])
		note = self._find(orders.get_order(sale["name"])["notes"][0]["name"])
		self.assertEqual(
			[(n["section"], n["taxable"], n["credit_note"]) for n in note], [("unregistered", -3000, True)]
		)

	def test_an_opening_balance_is_not_a_sale(self):
		customer = parties.save_party("customer", f"GSTT Old {self.tag}", phone="9876543210")["name"]
		before = self._month()
		opening.add("customer", customer, 5000, add_days(today(), -1))
		self.assertEqual(self._since(before, "sales"), (0, 0, 0, 0))

	# ---- purchases --------------------------------------------------------- #
	def test_input_gst_matches_the_ledger_and_counts_when_entered(self):
		before, books = self._month(), self._ledger("purchases")
		far = f"GSTT Far Supplier {self.tag}"
		purchases.add_bill(
			far,
			[{"goods_item": self.backdrop, "qty": 2, "unit_cost": 1000}],
			bill_no="FAR-1",
			supplier_gstin=_gstin(self.away),
		)
		old = str(add_days(get_first_day(today()), -3))
		self._bill_dated(old)
		plain = f"GSTT No Number {self.tag}"
		purchases.add_bill(plain, [{"goods_item": self.backdrop, "qty": 1, "unit_cost": 500}], bill_no="N-1")

		self.assertEqual(self._since(before, "purchases"), (3000, 90, 90, 360))
		now = self._ledger("purchases")
		self.assertEqual(
			self._since(before, "purchases")[1:],
			tuple(flt(a - b, 2) for a, b in zip(now, books, strict=True)),
		)
		rows = {row["number"]: row for row in self._month()["purchases"]}
		self.assertEqual((rows["FAR-1"]["party"], rows["FAR-1"]["igst"]), (far, 360))
		late = rows[f"LATE-{self.tag}"]
		self.assertEqual((late["date"], late["entered"]), (old, today()))
		self.assertNotIn("N-1", rows)
		last = gst_report.month(str(add_months(today(), -1))[:7])
		self.assertNotIn(f"LATE-{self.tag}", [row["number"] for row in last["purchases"]])

	def _bill_dated(self, day):
		return purchases.add_bill(
			frappe.db.get_value("Supplier", self.supplier, "supplier_name"),
			[{"goods_item": self.backdrop, "qty": 1, "unit_cost": 1000}],
			bill_no=f"LATE-{self.tag}",
			bill_date=day,
		)

	# ---- the files --------------------------------------------------------- #
	def test_the_excel_file_has_every_section_and_the_purchases(self):
		from openpyxl import load_workbook

		sale = self._sell("Near", registered_in=self.home)
		month = self._month()
		gst_report.excel(self.this_month)
		self.assertEqual(frappe.response["type"], "binary")
		self.assertEqual(frappe.response["filename"], f"GST-{self.this_month}.xlsx")
		book = load_workbook(io.BytesIO(frappe.response["filecontent"]))
		for name in ("B2B", "B2C Small", "CDNR-REG", "HSN - B2B", "Document Issued Summary", "Purchases"):
			self.assertIn(name, book.sheetnames)
		cells = [c for row in book["B2B"].iter_rows(values_only=True) for c in row]
		self.assertIn(sale["bill_no"], cells)
		bills_in = list(book["Purchases"].iter_rows(min_row=2, values_only=True))
		self.assertEqual(len(bills_in), len(month["purchases"]))
		self.assertAlmostEqual(sum(r[5] for r in bills_in), month["purchases_total"]["cgst"], 2)

	def test_the_portal_file_carries_the_same_figures(self):
		near = self._sell("Near", qty=2, registered_in=self.home)
		self._sell("Far", registered_in=self.away)
		self._sell("Counter")
		returns.take_back(near["name"], [{"line": near["items"][0]["line"], "qty": 1}])
		month = self._month()
		gst_report.portal_file(self.this_month)
		made = json.loads(frappe.response["filecontent"])
		self.assertTrue(frappe.response["filename"].endswith(".json"))
		self.assertEqual((made["gstin"], made["fp"]), (self.gstin, today()[5:7] + today()[:4]))

		def items(section, docs):
			for party in made.get(section, []):
				for doc in party[docs]:
					yield from (i["itm_det"] for i in doc["itms"])

		taxed = [
			*items("b2b", "inv"),
			*made.get("b2cs", []),
			*items("b2cl", "inv"),
		]
		back = list(items("cdnr", "nt"))
		self.assertTrue(back)
		total = month["sales_total"]
		nil = sum(row["taxable"] for row in month["sales"] if row["section"] == "no_gst")
		for key, theirs in (("taxable", "txval"), ("cgst", "camt"), ("igst", "iamt")):
			net = sum(flt(i.get(theirs)) for i in taxed) - sum(abs(flt(i.get(theirs))) for i in back)
			self.assertAlmostEqual(net, total[key] - (nil if key == "taxable" else 0), 1)

	# ---- which month ------------------------------------------------------- #
	def test_the_cash_flow_ends_on_what_cash_and_bank_moved_by(self):
		"""ERPNext's own leaves GST out; a gym's report stays as ERPNext makes it."""
		was = frappe.db.get_single_value("Business Settings", "vertical")
		self.addCleanup(frappe.db.set_single_value, "Business Settings", "vertical", was)
		self._sell("Cash", qty=2)
		start, end = add_months(get_first_day(today()), -1), get_last_day(today())

		def flow(vertical):
			frappe.db.set_single_value("Business Settings", "vertical", vertical)
			data = financial_reports.build("cash_flow", start, end, "Monthly")
			return data["columns"][1:], {row["section"]: row for row in data["rows"]}

		def moved(since):
			return flt(
				frappe.db.sql(
					"""SELECT SUM(g.debit - g.credit) FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
					WHERE g.company = %s AND a.account_type IN ('Cash', 'Bank') AND g.posting_date BETWEEN %s AND %s""",
					(self.company, since, end),
				)[0][0],
				2,
			)

		added = "Net Change in GST and other balances"
		columns, gym = flow("Gym")
		self.assertNotIn(added, gym)
		_, props = flow("Event Props")
		self.assertEqual(columns[-1]["fieldname"], "total")
		self.assertEqual(props["Net Change in Cash"]["total"], moved(start))
		self.assertEqual(props["Net Change in Cash"][columns[-2]["fieldname"]], moved(get_first_day(today())))
		for column in (c["fieldname"] for c in columns):
			sections = ("Operations", "Investing", "Financing")
			self.assertEqual(
				props["Net Change in Cash"][column],
				flt(sum(props[f"Net Cash from {name}"][column] for name in sections), 2),
			)
			self.assertEqual(
				flt(props["Net Cash from Operations"][column] - props[added][column], 2),
				flt(gym["Net Cash from Operations"][column], 2),
			)

	def test_the_balance_sheet_runs_on_into_a_new_year(self):
		"""ERPNext's own counts only the dates asked for, and is blank on the first day of April."""
		was = frappe.db.get_single_value("Business Settings", "vertical")
		self.addCleanup(frappe.db.set_single_value, "Business Settings", "vertical", was)
		frappe.db.set_single_value("Business Settings", "vertical", "Event Props")
		self._sell("Balance", qty=2)
		new_year = add_days(get_fiscal_year(today(), company=self.company)[2], 1)
		if not get_fiscal_years(new_year, company=self.company, boolean=True):
			frappe.set_user("Administrator")
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": f"T{self.tag}",
					"year_start_date": new_year,
					"year_end_date": add_days(add_months(new_year, 12), -1),
					"companies": [{"company": self.company}],
				}
			).insert()
			frappe.set_user(OWNER_USER)

		def assets(day):
			return flt(
				frappe.db.sql(
					"""SELECT SUM(g.debit - g.credit) FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
					WHERE g.company = %s AND a.root_type = 'Asset' AND g.posting_date <= %s""",
					(self.company, day),
				)[0][0],
				2,
			)

		def shown(start, end, periodicity):
			data = financial_reports.build("balance_sheet", start, end, periodicity)
			row = next(r for r in data["rows"] if str(r["account"]).startswith("Total Asset"))
			return [flt(row[c["fieldname"]], 2) for c in data["columns"][1:]]

		self.assertTrue(assets(new_year))
		self.assertEqual(shown(new_year, add_days(new_year, 14), "Yearly"), [assets(new_year)])
		month, before = get_first_day(today()), add_months(get_first_day(today()), -1)
		self.assertEqual(
			shown(before, get_last_day(today()), "Monthly"),
			[assets(add_days(month, -1)), assets(get_last_day(today()))],
		)

	def test_it_opens_on_last_month_and_not_on_one_to_come(self):
		self.assertEqual(gst_report.month()["month"], str(add_months(get_first_day(today()), -1))[:7])
		for wrong in (str(add_months(today(), 1))[:7], "2026-13", "soon", "' OR 1=1"):
			self._refused("Select a month", gst_report.month, wrong)

	def test_a_business_without_a_gst_number(self):
		frappe.db.set_value("Company", self.company, "gstin", None)
		self.addCleanup(frappe.db.set_value, "Company", self.company, "gstin", self.gstin)
		self.assertEqual(self._month(), {"month": self.this_month, "registered": False})
		self._refused("no GST number", gst_report.excel, self.this_month)
		self._refused("no GST number", gst_report.portal_file, self.this_month)

	# ---- who sees it ------------------------------------------------------- #
	def test_only_the_owner_and_the_accountant(self):
		for user in (OWNER_USER, BOOKS_USER):
			frappe.set_user(user)
			for fn in METHODS:
				with self.subTest(user=user, fn=fn.__name__):
					fn(self.this_month)
					self.assertEqual(frappe.session.user, user)
		for user in (SALES_USER, BUYER_USER, STAFF_USER):
			frappe.set_user(user)
			for fn in METHODS:
				with self.subTest(user=user, fn=fn.__name__), self.assertRaises(frappe.PermissionError):
					fn(self.this_month)

	def test_the_accountants_way_in_is_these_reports_and_no_more(self):
		def asks(user, method, verb="GET"):
			frappe.set_user(user)
			set_request(method=verb, path=f"/api/method/netgainz.net_gainz.accounting.{method}")
			try:
				permissions.confine_staff()
				return True
			except frappe.PermissionError:
				return False

		self.addCleanup(setattr, frappe.local, "request", None)
		ours = (
			"gst_report.month",
			"gst_report.excel",
			"gst_report.portal_file",
			"financial_reports.get_financial_report",
			"financial_reports.accountant_pack",
		)
		for method in ours:
			self.assertTrue(asks(BOOKS_USER, method), method)
			self.assertFalse(asks(BOOKS_USER, method, "POST"), method)
			self.assertFalse(asks(SALES_USER, method), method)
			self.assertFalse(asks(BUYER_USER, method), method)
		for method in ("income_report.get_income", "gst_report.month.x", "financial_reports.build"):
			self.assertFalse(asks(BOOKS_USER, method), method)
