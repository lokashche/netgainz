# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""What happens to entries already made when the owner changes a setting: nothing.

Pinned: no setting changes a row of the books or what an invoice or estimate already given
says; and when the owner accepts new numbers for old invoices, only the number changes,
everywhere it is written, and each invoice keeps its earlier one.
"""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, today

from netgainz.net_gainz.operations import (
	bills,
	business,
	estimates,
	goods,
	numbering,
	orders,
	parties,
	payments,
	renumbering,
	returns,
)
from netgainz.net_gainz.operations.numbering import CREDIT_NOTE, ESTIMATE, INVOICE, ORDER
from netgainz.net_gainz.operations.test_numbering import NumberCase
from netgainz.net_gainz.operations.test_orders import STAFF_USER
from netgainz.net_gainz.operations.test_pictures import BANK, picture

BOOKS = (
	"Sales Invoice",
	"Sales Invoice Item",
	"Sales Taxes and Charges",
	"Payment Entry",
	"Payment Entry Reference",
	"Journal Entry",
	"Journal Entry Account",
	"GL Entry",
	"Payment Ledger Entry",
	"Stock Ledger Entry",
	"Sales Order",
	"Sales Order Item",
	"Customer Order",
	"Customer Order Item",
	"Customer Estimate",
)


def _rows(doctype) -> dict:
	return {r.name: r for r in frappe.db.sql(f"SELECT * FROM `tab{doctype}`", as_dict=True)}


class TestOldEntries(NumberCase):
	def test_no_setting_changes_what_is_already_made(self):
		pin = business.details()["address"]["pincode"]
		home = {"line": "1 Old Road", "city": "Old City", "pincode": pin}
		self.addCleanup(frappe.clear_document_cache, "GST Settings", "GST Settings")
		business.save_hsn_digits(4)
		goods.set_hsn(self.backdrop, "6702")
		logo = picture(kind="PNG")
		business.save_details(phone="9000000001", email="old@test.in", note="Old note", logo=logo)
		parties.save_party("customer", self.buyer, phone="9000000001", **home)
		who = frappe.db.get_value("Customer", {"customer_name": self.buyer})
		sold = self._sell(qty=2, paid=1000, mode="Cash")
		note = returns.take_back(self._sell(qty=1)["name"], reason="x")
		ordered = self._order(qty=1, advance=500, customer=self.buyer)
		quote = estimates.save_estimate(self.buyer, self._line(2), discount=100)
		papers = lambda: [  # noqa: E731
			bills._bill(sold["name"]),
			bills._bill(note["name"]),
			bills._bill(note["name"], note["note"]),
			estimates._paper(quote["name"]),
		]
		books, said = {d: _rows(d) for d in BOOKS}, papers()

		for document, prefix in ((INVOICE, "I/"), (CREDIT_NOTE, "C/"), (ESTIMATE, "E/"), (ORDER, "O-")):
			self._set(document, prefix=self.pre + prefix)
		business.save_hsn_digits(6)
		goods.set_hsn(self.backdrop, "670290")
		goods.set_price(self.backdrop, 9999)
		frappe.db.set_value("Goods Item", self.backdrop, {"gst_rate": 5, "unit": "Set"})
		new = {"line": "2 New Road", "city": "New City", "pincode": pin}
		parties.save_party("customer", f"{self.buyer} New", name=who, phone="9000000002", **new)
		business.save_details(
			"9000000002", "new@test.in", "shop@test", note="New", remove_logo=1, address=new, **BANK
		)
		frappe.db.set_value("Company", self.company, "gstin", None)

		for doctype, before in books.items():
			now = _rows(doctype)
			self.assertEqual([n for n, row in before.items() if now.get(n) != row], [], doctype)
		for before, after in zip(said, papers(), strict=True):
			# Where to pay is today's, so that nobody pays into an old account.
			self.assertEqual(after.pop("bank")["bank"], BANK["bank_name"])
			self.assertEqual(bool(after.pop("upi")), after.get("balance", 0) > 0)
			before.pop("bank"), before.pop("upi")
			self.assertEqual(before, after)
		self.assertEqual(orders.get_order(ordered["name"])["total"], ordered["total"])

	def test_details_on_existing_invoices_change_only_if_the_owner_says(self):
		def shown(sale):
			paper = bills._bill(sale["name"])
			return paper["contact"].removeprefix("Phone "), paper["note"], bool(paper["logo"])

		logos = lambda: frappe.db.count("File", {"attached_to_doctype": business.EARLIER})  # noqa: E731
		business.save_details("1", note="One", logo=picture(kind="PNG"), update_existing=1)
		one = self._sell(qty=1)
		quote = estimates.save_estimate(self.buyer, self._line(1))
		business.save_details("2", note="One")
		two = self._sell(qty=1)
		self.assertEqual(shown(one), ("1", "One", True))
		saved = business.save_details("2", note="Two", logo=picture(kind="PNG", size=(30, 30)))
		three = self._sell(qty=1)
		self.assertEqual((shown(one), shown(two)), (("1", "One", True), ("2", "One", True)))
		self.assertEqual(shown(three), ("2", "Two", True))
		self.assertNotEqual(bills._bill(two["name"])["logo"], bills._bill(three["name"])["logo"])
		self.assertEqual(saved["earlier"], saved["made"])
		self.assertEqual(business.details()["earlier"], saved["made"])
		self.assertEqual(logos(), 1)
		# Saving again with nothing new keeps nothing more.
		kept = frappe.db.count(business.EARLIER)
		business.save_details("2", note="Two")
		self.assertEqual(frappe.db.count(business.EARLIER), kept)

		# An estimate changed since then is a new one to the customer.
		self.assertEqual(estimates._paper(quote["name"])["contact"], "Phone 1")
		estimates.save_estimate(self.buyer, self._line(2), estimate=quote["name"])
		self.assertEqual(estimates._paper(quote["name"])["contact"], "Phone 2")

		# A return on an old invoice is a new paper.
		note = returns.take_back(one["name"], reason="x")["note"]
		self.assertEqual(bills._bill(one["name"], note)["note"], "Two")
		self.assertEqual(bills._bill(one["name"])["note"], "One")

		business.save_details("2", note="Two", update_existing=1)
		self.assertEqual({shown(s) for s in (one, two, three)}, {("2", "Two", True)})
		self.assertEqual((logos(), business.details()["earlier"]), (0, 0))
		business.save_details("2", note="Two", remove_logo=1)
		self.assertEqual((shown(one)[2], shown(self._sell(qty=1))[2]), (True, False))


class TestRenumbering(NumberCase):
	def setUp(self):
		super().setUp()
		rename = renumbering._rename

		def as_when_live(numbers):
			"""In a test Frappe looks through every table again for each invoice."""
			with patch.dict(frappe.flags, {"in_test": False}):
				rename(numbers)

		renaming = patch.object(renumbering, "_rename", side_effect=as_when_live)
		renaming.start()
		self.addCleanup(renaming.stop)

	def _new(self, document=INVOICE, **kw):
		"""Accept what the owner is shown."""
		shown = renumbering.preview(document, today(), **kw)
		return renumbering.renumber(
			document, shown["start"], shown["first"], len(shown["changes"]), accepted=1
		)

	def _still_said(self, numbers) -> set:
		"""Every column of the database that has one of ``numbers`` in it."""
		found, words = set(), "|".join(numbers)
		for table, column in frappe.db.sql(
			"""SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE()
			AND data_type IN ('varchar', 'text', 'mediumtext', 'longtext') AND table_name LIKE 'tab%%'"""
		):
			if frappe.db.sql(f"SELECT 1 FROM `{table}` WHERE `{column}` REGEXP %s LIMIT 1", words):
				found.add(f"{table.removeprefix('tab')}.{column}")
		return found

	def test_only_when_the_owner_accepts(self):
		old = self._sell(qty=1)["bill_no"]
		self.assertGreaterEqual(self._set()["waiting"], 1)
		self._refused("Confirm", renumbering.renumber, INVOICE, today(), 1, 1)
		self.assertTrue(frappe.db.exists("Sales Invoice", old))
		shown = renumbering.preview(INVOICE, today())
		self.assertIn(old, [c["old"] for c in shown["changes"]])
		self.assertTrue(frappe.db.exists("Sales Invoice", old))
		count = len(shown["changes"])
		self._refused("Check it again", renumbering.renumber, INVOICE, today(), 1, count + 1, accepted=1)
		frappe.set_user(STAFF_USER)
		for call in (
			lambda: renumbering.preview(INVOICE),
			lambda: renumbering.renumber(INVOICE, today(), 1, count, accepted=1),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_only_the_number_changes(self):
		first = self._sell(qty=2, paid=1000, mode="UPI")
		second = self._sell(qty=1)
		note = returns.take_back(second["name"], reason="x")["note"]
		third = bills.correct_bill(self._sell(qty=1, paid=3540)["name"], self._line(1, 2900), reason="price")
		mine = [first["bill_no"], second["bill_no"], third["corrects"]["bill_no"], third["bill_no"]]
		owed, books = self._ledger(first["customer"]), {d: _rows(d) for d in BOOKS}
		papers = [bills._bill(o["name"]) for o in (first, second, third)]

		self._set()
		self._set(CREDIT_NOTE, prefix=f"{self.pre}C/")
		shown, notes = (
			{c["old"]: c["new"] for c in renumbering.preview(document, today())["changes"]}
			for document in (INVOICE, CREDIT_NOTE)
		)
		counts = sorted(int(new.split("/")[1]) for new in shown.values())
		self.assertEqual(self._new()["renumbered"], len(shown))
		self.assertEqual(self._new(CREDIT_NOTE)["renumbered"], len(notes))
		self.assertEqual(orders.get_order(second["name"])["notes"][0]["name"], notes[note])
		self.assertTrue(notes[note].startswith(f"{self.pre}C/"))

		# In order, without a gap, and the next sale goes on from there.
		self.assertEqual(counts, list(range(1, len(counts) + 1)))
		self.assertEqual([shown[n] for n in mine], sorted(shown[n] for n in mine))
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/{len(counts) + 1:04d}")

		# Every row of the books is there, the same but for the number.
		shown |= notes
		renamed = lambda text: next(  # noqa: E731
			(text.replace(old, new) for old, new in shown.items() if old in text), text
		)
		for doctype, before in books.items():
			now = _rows(doctype)
			for name, row in before.items():
				after = now[shown.get(name, name) if doctype == "Sales Invoice" else name]
				for field, value in row.items():
					if field in ("earlier_number", "modified", "modified_by"):
						continue
					# One sentence can name both the invoice and its credit note.
					want = value
					if (isinstance(value, str) and field != "name") or doctype == "Sales Invoice":
						while isinstance(want, str) and renamed(want) != want:
							want = renamed(want)
					self.assertEqual(after[field], want, f"{doctype} {name} {field}")
		self.assertEqual(self._ledger(first["customer"]), owed + 3540)

		# The papers say the new number, and the earlier one.
		for before, order in zip(papers, (first, second, third), strict=True):
			after = bills._bill(order["name"])
			self.assertEqual(after["number"], shown[before["number"]])
			self.assertEqual(after["earlier_number"], before["number"])
			for key in ("date", "total", "taxes", "lines", "paid", "balance", "buyer", "seller"):
				self.assertEqual(after[key], before[key])
			self.assertIn(f"Earlier number {before['number']}", bills.bill_html(order["name"]))
		self.assertEqual([p["reference"] for p in orders.get_order(first["name"])["payments"]], [None])
		self.assertIn(mine[0], [b["earlier_number"] for b in bills.overview()["bills"]])
		self.assertLessEqual(
			self._still_said((*mine, note)),
			{"Sales Invoice.earlier_number", "Comment.content", "Version.data"},
		)

		# And they still work.
		paid = orders.get_order(first["name"])["payments"][0]["name"]
		payments.reverse(paid, reason="x")
		self.assertEqual(orders.get_order(first["name"])["balance"], first["total"])
		returns.take_back(first["name"], reason="x")
		self.assertEqual(renumbering.preview(INVOICE, today())["changes"], [])

	def test_nothing_is_left_behind_in_the_books(self):
		sold = self._sell(qty=1)
		self._set()
		with patch("frappe.model.rename_doc.get_dynamic_link_map", return_value={}):
			self._refused("No changes were saved", self._new)
		self.assertEqual(orders.get_order(sold["name"])["bill_no"], sold["bill_no"])
		self.assertTrue(frappe.db.exists("GL Entry", {"voucher_no": sold["bill_no"]}))

	def test_later_when_some_already_follow_the_format(self):
		old = self._sell(qty=1)
		self._set(next=41)
		new = self._sell(qty=1)
		self.assertEqual(new["bill_no"], f"{self.pre}/0041")
		shown = renumbering.preview(INVOICE, today())
		self.assertEqual(shown["first"], 41)
		self._new()
		first, second = (orders.get_order(o["name"])["bill_no"] for o in (old, new))
		self.assertLess(first, second)
		self.assertEqual(self._sell(qty=1)["bill_no"], f"{self.pre}/{41 + len(shown['changes']):04d}")

	def test_two_that_trade_numbers(self):
		self._set()
		one, two = self._sell(qty=1), self._sell(qty=2)
		frappe.db.set_value("Sales Invoice", two["bill_no"], "creation", add_days(one["order_date"], -1))
		self._new()
		self.assertEqual(orders.get_order(two["name"])["earlier_number"], two["bill_no"])
		self.assertLess(orders.get_order(two["name"])["bill_no"], orders.get_order(one["name"])["bill_no"])

	def test_what_is_refused(self):
		self._refused("Save the number format", renumbering.preview, INVOICE)
		sold = self._sell(qty=1)
		self._set()
		for document in (ESTIMATE, ORDER):
			self._refused("Save the number format", renumbering.preview, document)
			self.assertEqual(renumbering.waiting(document), 0)
		self._refused("this financial year", renumbering.preview, INVOICE, "2020-01-01")
		self._refused("1 or more", renumbering.preview, INVOICE, today(), 0)
		self._refused("GST allows 16", renumbering.preview, INVOICE, today(), 10**13)
		with patch.object(renumbering, "MOST", 0):
			self._refused("at one time", renumbering.preview, INVOICE, today())
		with patch.object(renumbering.period_lock, "is_period_locked", return_value=True):
			self._refused("accounts are closed", renumbering.preview, INVOICE, today())
		frappe.db.set_value("Sales Invoice", sold["bill_no"], "ewaybill", "123456789012")
		self._refused("e-way bill", renumbering.preview, INVOICE, today())
		frappe.db.set_value("Sales Invoice", sold["bill_no"], "ewaybill", None)
		# A number outside the dates chosen is not taken from its invoice.
		frappe.db.set_value("Sales Invoice", sold["bill_no"], "posting_date", add_days(today(), -1))
		renumbering._rename({sold["bill_no"]: f"{self.pre}/0001"})
		self._sell(qty=1)
		self._set(prefix=f"{self.pre}X/")
		self._set(next=5)
		self._refused("already used outside", renumbering.preview, INVOICE, today(), 1)

	def test_the_period_offered(self):
		with (
			patch.object(renumbering, "today", return_value="2031-08-20"),
			patch.object(numbering, "_year_begins", return_value=4),
		):
			for restart, start in (
				("Never", "2031-04-01"),
				("Financial year", "2031-04-01"),
				("Calendar year", "2031-04-01"),
				("Quarter", "2031-07-01"),
				("Month", "2031-08-01"),
			):
				self.assertEqual(renumbering._period_start(restart), getdate(start), restart)
