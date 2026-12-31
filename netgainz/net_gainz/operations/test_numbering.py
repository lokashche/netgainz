# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""How documents are numbered, and how long an HSN code must be.

Pinned: until the owner sets a format nothing changes; after that numbers follow it
without a gap, restart when it says, and never repeat; a format GST would refuse, or one
that would repeat after a restart, is refused when it is set; and a code too short for the
business is refused in plain words, with old invoices still returnable.
"""

from unittest.mock import patch

import frappe
from frappe.utils import getdate, today

from netgainz.net_gainz.operations import bills, business, goods, numbering, orders, returns
from netgainz.net_gainz.operations.numbering import CREDIT_NOTE, ESTIMATE, INVOICE, ORDER
from netgainz.net_gainz.operations.test_go_live import GoLiveCase
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER


class NumberCase(GoLiveCase):
	def setUp(self):
		super().setUp()
		for document in numbering.DOCUMENTS:
			frappe.db.delete(numbering.SETTINGS, {"document": document})
		self.pre = self.tag[:3].upper() + "Z"
		self._year_from(4)

	def _year_from(self, month):
		"""The financial year starts in this month, whichever one the test company has."""
		year = patch.object(numbering, "_year_begins", return_value=month)
		year.start()
		self.addCleanup(year.stop)

	def _set(self, document=INVOICE, **kw):
		how = {"prefix": f"{self.pre}/", "digits": 4, "restart": "Never", "next": 1, **kw}
		return numbering.save_format(document, **how)


class TestNumbers(NumberCase):
	def test_nothing_changes_until_it_is_set(self):
		shown = {f["document"]: f for f in numbering.formats()}
		self.assertEqual(self._order(qty=1)["name"], shown[ORDER]["example"])
		self.assertEqual(self._sell(qty=1)["bill_no"], shown[INVOICE]["example"])
		after = {f["document"]: f for f in numbering.formats()}
		self.assertEqual(after[INVOICE]["next"], shown[INVOICE]["next"] + 1)

	def test_invoices_follow_the_format(self):
		self.assertEqual(self._set(next=248, suffix="/X")["example"], f"{self.pre}/0248/X")
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0248/X")
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0249/X")
		self._set(next=250, leading_zeros=0)
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/250")

	def test_a_refused_sale_uses_no_number(self):
		self._set()
		self._refused("more than", self._sell, 1, paid=99999999)
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0001")

	def test_credit_notes_and_orders_have_their_own(self):
		self._set()
		self._set(CREDIT_NOTE, prefix=f"{self.pre}C/")
		self._set(ORDER, prefix=f"{self.pre}O-", digits=3)
		order = self._order(qty=2)
		self.assertEqual(order["name"], f"{self.pre}O-001")
		self.assertEqual(orders.deliver(order["name"])["bill_no"], f"{self.pre}/0001")
		self.assertEqual(returns.take_back(order["name"], reason="x")["note"], f"{self.pre}C/0001")
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0002")
		# An invoice made at the counter takes no order number.
		self.assertEqual(self._order(qty=1)["name"], f"{self.pre}O-002")
		self._refused("already used for credit", self._set, prefix=f"{self.pre}C/", next=9)

	def test_they_restart_by_the_date_on_the_document(self):
		self._set(ESTIMATE, prefix="Q{FY}/", restart="Financial year", next=7)
		march, april = getdate("2031-03-31"), getdate("2031-04-01")
		take = lambda day: numbering.take(ESTIMATE, day)  # noqa: E731
		self.assertEqual([take(march), take(march)], ["Q30-31/0001", "Q30-31/0002"])
		self.assertEqual([take(april), take(march)], ["Q31-32/0001", "Q30-31/0003"])
		self._set(ESTIMATE, prefix="Q{YY}{MM}-", restart="Month")
		self.assertEqual([take(march), take(april), take(april)], ["Q3103-0001", "Q3104-0001", "Q3104-0002"])
		self._set(ESTIMATE, prefix="K{YYYY}{MM}-", restart="Quarter")
		self.assertEqual(
			[take(march), take(april), take(getdate("2031-05-02"))],
			["K203103-0001", "K203104-0001", "K203105-0002"],
		)
		self._set(ESTIMATE, prefix="C{YY}-", restart="Calendar year")
		self.assertEqual([take(march), take(april)], ["C31-0001", "C31-0002"])
		self._year_from(1)
		self._set(ESTIMATE, prefix="J{FY}/", restart="Financial year")
		march, april = getdate("2041-03-31"), getdate("2041-04-01")
		self.assertEqual([take(march), take(april)], ["J41/0001", "J41/0002"])

	def test_a_number_already_there_is_passed_over(self):
		self._set()
		self._sell(qty=1)
		self._set(prefix=f"{self.pre}B/")
		self._sell(qty=1)
		self._refused("already used", self._set)
		self._set(next=3)
		self._sell(qty=1)
		self._set(next=2)
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0002")
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/0004")

	def test_formats_that_cannot_work_are_refused(self):
		self._refused("month and the year", self._set, restart="Month")
		self._refused("month and the year", self._set, prefix="A{MM}/", restart="Month")
		self._refused("financial year", self._set, prefix="A{YY}/", restart="Financial year")
		self._refused("the year", self._set, restart="Calendar year")
		self._refused("GST allows 16", self._set, prefix="BUSINESS/{FY}/", digits=5)
		self._refused("only letters", self._set, prefix="A#")
		self._refused("only letters", self._set, prefix="/A")
		self._refused("only letters", self._set, prefix="A{DD}/")
		self._refused("1 to 10", self._set, digits=0)
		self._refused("1 or more", self._set, next=0)
		self.assertFalse(frappe.db.exists(numbering.SETTINGS, INVOICE))
		self.assertEqual(self._set(prefix="A{YY}{MM}/", restart="Financial year")["next"], 1)

	def test_only_the_owner(self):
		frappe.set_user(STAFF_USER)
		for call in (numbering.formats, self._set, lambda: business.save_hsn_digits(6)):
			with self.assertRaises(frappe.PermissionError):
				call()
		with self.assertRaises(frappe.PermissionError):
			goods.set_hsn(self.backdrop, "6702")

	def test_the_paper_and_the_gst_return_take_a_slash(self):
		from netgainz.net_gainz.accounting import gst_report

		self._set(prefix=self.pre + "/{FY}/")
		first, second = self._sell(qty=1), self._sell(qty=1)
		self.assertIn(first["bill_no"], bills.bill_html(first["name"]))
		bills.bill_pdf(first["name"])
		self.assertNotIn("/", frappe.local.response.filename)
		gst_report.portal_file(str(today())[:7])
		issued = frappe.parse_json(frappe.response["filecontent"].decode())["doc_issue"]["doc_det"]
		ranges = [(d["from"], d["to"], d["totnum"]) for part in issued for d in part["docs"]]
		self.assertIn((first["bill_no"], second["bill_no"], 2), ranges)


class TestHsn(NumberCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.clear_document_cache, "GST Settings", "GST Settings")
		business.save_hsn_digits(4)
		goods.set_hsn(self.backdrop, "6702")

	def test_short_codes_are_named_and_refused(self):
		sold = self._sell(qty=1)
		waiting = self._order(qty=1)
		self.assertNotIn(self.backdrop, [g.name for g in business.details()["short_hsn"]])
		after = business.save_hsn_digits(6)
		self.assertEqual(after["hsn_digits"], 6)
		self.assertIn(self.backdrop, [g.name for g in after["short_hsn"]])
		self._refused("at least 6 digits. For example: 6702", self._sell, 1)
		self._refused("too short", orders.deliver, waiting["name"])
		self._refused("too short", goods.set_price, self.backdrop, 3100)
		self._refused("too short", goods.save_goods, f"New {self.tag}", 10, 18, "7326")
		self._refused("not a valid", goods.set_hsn, self.backdrop, "670299")
		other = goods.save_goods(f"Other {self.tag}", 10, 18, "732690")["name"]
		goods.set_hsn([self.backdrop, other], "670290")
		self.assertEqual(frappe.db.get_value("Goods Item", other, "gst_hsn_code"), "670290")
		self.assertNotIn(self.backdrop, [g.name for g in business.details()["short_hsn"]])
		self.assertEqual(orders.deliver(waiting["name"])["status"], "Delivered")
		# The old invoice keeps its short code, and its goods can still come back.
		self.assertEqual(bills._bill(sold["name"])["lines"][0]["hsn"], "6702")
		note = returns.take_back(sold["name"], reason="x")["note"]
		self.assertEqual(bills._bill(sold["name"], note)["lines"][0]["hsn"], "670290")

	def test_a_service_never_needs_eight(self):
		business.save_hsn_digits(8)
		self._refused("at least 8", goods.set_hsn, self.backdrop, "670290")
		goods.set_hsn(self.backdrop, "67029090")
		self._refused("at least 6", goods.save_goods, f"Van {self.tag}", 10, 18, "9965", track_stock=0)
		van = goods.save_goods(f"Van {self.tag}", 10, 18, "996511", track_stock=0)["name"]
		bill = bills.create_bill(self.buyer, [*self._line(1), {"goods_item": van, "qty": 1, "rate": 10}])
		self.assertEqual({r["hsn"] for r in bills._bill(bill["name"])["lines"]}, {"67029090", "996511"})
		self._refused("4, 6 or 8", business.save_hsn_digits, 5)
