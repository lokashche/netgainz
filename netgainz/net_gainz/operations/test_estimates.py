# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Prices given before a sale, sales left half entered, and orders changed before delivery.

Pinned: an estimate says exactly what the invoice made from it will say, holds no stock
and leaves no trace in the accounts; it is converted once; a draft is gone when its sale is
made; a changed order keeps its number and its advance; and a customer in another state
without a GSTIN is charged IGST.
"""

import frappe
from frappe.utils import add_days, flt, today

from netgainz.net_gainz.operations import bills, estimates, goods, orders, parties
from netgainz.net_gainz.operations.test_go_live import GoLiveCase
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER


class EstimateCase(GoLiveCase):
	def setUp(self):
		super().setUp()
		self.draft = f"draft{self.tag}"

	def _quote(self, qty=4, **kw):
		return estimates.save_estimate(self.buyer, self._line(qty), **kw)

	def _draft(self, kind="Invoice", qty=2, **kw):
		return estimates.save_draft(kw.pop("draft", self.draft), kind, self._line(qty), **kw)["name"]

	def _drafts(self, kind="Invoice"):
		return [d["name"] for d in estimates.drafts(kind)]

	def _books(self):
		return [
			frappe.db.count(d) for d in ("Sales Order", "Sales Invoice", "GL Entry", "Stock Ledger Entry")
		]


class TestEstimates(EstimateCase):
	def test_it_says_what_the_invoice_will(self):
		books, level = self._books(), self._level()
		quote = self._quote(discount=1000, valid_until=add_days(today(), 10))
		self.assertEqual((quote["total"], quote["gst"]), (12980, 1980))
		self.assertEqual((self._books(), self._level()), (books, level))
		page = estimates.html(quote["name"])
		for text in (quote["number"], "not a tax invoice", "Valid until", "CGST", "12,980.00"):
			self.assertIn(text, page)
		for text in ("Tax Invoice", "Balance due", "Original for recipient"):
			self.assertNotIn(text, page)
		bill = bills.create_bill(
			self.buyer, self._line(4), 0, "Cash", discount=quote["discount"], source=quote["name"]
		)
		self.assertEqual((bill["total"], bill["gst"]), (quote["total"], quote["gst"]))
		now = estimates.get(quote["name"])
		self.assertEqual((now["status"], now["converted_to"]["bill_no"]), ("Converted", bill["bill_no"]))
		self._refused("already been converted", self._order, 1, customer=self.buyer, source=quote["name"])
		self._refused("already been converted", self._quote, estimate=quote["name"])
		self.assertEqual(self._level().on_hand, level.on_hand - 4)

	def test_it_may_be_for_more_than_is_in_stock(self):
		self.assertEqual(self._quote(qty=500)["items"][0]["qty"], 500)

	def test_changing_and_closing_it(self):
		quote = self._quote()
		again = self._quote(qty=2, estimate=quote["name"])
		self.assertEqual((again["number"], again["revision"]), (quote["number"], 1))
		self.assertEqual(again["total"], 7080)
		self.assertIn("Revision 1", estimates.html(quote["name"]))
		self.assertEqual(estimates.close(quote["name"])["status"], "Closed")
		self._refused("Only an open", estimates.close, quote["name"])
		self.assertEqual(self._quote(estimate=quote["name"])["status"], "Open")
		order = self._order(qty=3, customer=self.buyer, source=quote["name"])
		self.assertEqual(estimates.get(quote["name"])["converted_to"]["name"], order["name"])

	def test_what_is_refused(self):
		self._refused("Select a customer", estimates.save_estimate, "Walk-in Customer", self._line())
		self._refused("in the past", self._quote, valid_until=add_days(today(), -1))
		self._refused("less than the subtotal", self._quote, discount=12000)
		self._refused("no longer exists", estimates.get, "nothing")

	def test_a_late_one_is_marked(self):
		quote = self._quote(valid_until=today())
		self.assertFalse(quote["expired"])
		frappe.db.set_value("Customer Estimate", quote["name"], "valid_until", add_days(today(), -1))
		self.assertTrue(estimates.get(quote["name"])["expired"])


class TestDrafts(EstimateCase):
	def test_kept_changed_and_finished(self):
		books = self._books()
		self._draft(customer_name=self.buyer, discount=300, discount_by="5")
		self._draft(qty=3, customer_name=self.buyer)
		self.assertEqual(self._books(), books)
		self.assertEqual(self._drafts().count(self.draft), 1)
		self.assertNotIn(self.draft, self._drafts("Order"))
		self.assertNotIn(self.draft, [e["name"] for e in estimates.list_estimates()])
		kept = estimates.get(self.draft)
		self.assertEqual(
			(kept["items"][0]["qty"], kept["customer_name"], kept["number"]), (3, self.buyer, None)
		)
		self._refused("Save the estimate first", estimates.html, self.draft)
		self._sell(qty=3, source=self.draft)
		self.assertFalse(frappe.db.exists("Customer Estimate", self.draft))

	def test_a_refused_sale_keeps_the_draft(self):
		self._draft(qty=500)
		self._refused("available", self._sell, 500, source=self.draft)
		self.assertIn(self.draft, self._drafts())

	def test_a_draft_from_an_estimate_converts_it(self):
		quote = self._quote()
		self._draft(estimate=quote["name"])
		self.assertEqual(estimates.get(quote["name"])["status"], "Open")
		self._sell(qty=2, source=self.draft)
		self.assertEqual(estimates.get(quote["name"])["status"], "Converted")

	def test_a_draft_becomes_an_estimate(self):
		self._draft("Estimate")
		quote = self._quote(source=self.draft)
		self.assertNotIn(self.draft, self._drafts("Estimate"))
		self.assertTrue(quote["number"])

	def test_thrown_away(self):
		self._draft()
		estimates.discard_draft(self.draft)
		estimates.discard_draft(self.draft)
		self.assertNotIn(self.draft, self._drafts())
		# Thrown away on another phone while this one finishes the sale: the sale stands.
		self.assertEqual(self._sell(qty=1, source=self.draft)["status"], "Delivered")
		quote = self._quote()
		estimates.discard_draft(quote["name"])
		self.assertEqual(estimates.get(quote["name"])["status"], "Open")

	def test_what_is_refused(self):
		self._refused("at least one item", estimates.save_draft, self.draft, "Invoice", [])
		self._refused("could not be saved", estimates.save_draft, "../x", "Invoice", self._line())
		quote = self._quote()
		self._refused("already been saved", self._draft, draft=quote["name"])
		frappe.set_user(STAFF_USER)
		self.assertTrue(self._draft())


class TestChangedOrders(EstimateCase):
	def test_the_advance_stays_on_it(self):
		other = goods.save_goods(f"ORDT Lamp {self.tag}", 500, 18, "67029090", track_stock=0)["name"]
		order = self._order(qty=4, advance=5000, customer=self.buyer)
		lines = [*self._line(6, 2500), {"goods_item": other, "qty": 2, "rate": 500}]
		changed = orders.change_order(order["name"], lines, discount=1000, promised_on=add_days(today(), 3))
		self.assertEqual(changed["name"], order["name"])
		self.assertEqual((changed["total"], changed["gst"]), (17700, 2700))
		self.assertEqual((changed["paid"], changed["balance"], changed["discount"]), (5000, 12700, 1000))
		self.assertEqual(changed["promised_on"], str(add_days(today(), 3)))
		self.assertEqual((self._level().promised, len(changed["items"])), (6, 2))
		done = orders.deliver(order["name"], 12700, "Cash")
		self.assertEqual((done["total"], done["balance"], done["gst"]), (17700, 0, 2700))
		self.assertEqual(self._ledger(done["customer"]), 0)

	def test_only_the_discount(self):
		order = self._order(qty=4, customer=self.buyer)
		changed = orders.change_order(order["name"], self._line(4), discount=2000)
		self.assertEqual((changed["total"], changed["gst"]), (11800, 1800))
		bill = bills._bill(orders.deliver(order["name"])["name"])
		self.assertEqual((bill["total"], sum(t["amount"] for t in bill["taxes"])), (11800, 1800))
		self.assertEqual(flt(sum(r["taxable"] for r in bill["tax_table"]), 2), 10000)

	def test_what_is_refused(self):
		order = self._order(qty=4, advance=9000, customer=self.buyer)
		self._refused("available", orders.change_order, order["name"], self._line(11))
		self._refused("is more than the new total", orders.change_order, order["name"], self._line(1))
		self._refused(
			"in the past", orders.change_order, order["name"], self._line(4), promised_on="2020-01-01"
		)
		same = orders.get_order(order["name"])
		self.assertEqual((same["total"], same["paid"], self._level().promised), (14160, 9000, 4))
		orders.change_order(order["name"], self._line(10))
		orders.deliver(order["name"])
		self._refused("already been delivered", orders.change_order, order["name"], self._line(1))


class TestOtherState(EstimateCase):
	def test_without_a_gstin_the_address_decides_the_tax(self):
		pins = {
			"07": "110001",
			"24": "380001",
			"27": "400001",
			"29": "560001",
			"33": "600001",
			"36": "500001",
		}
		inside = pins.pop(self.gstin[:2])
		outside = next(iter(pins.values()))
		for pin, taxes in ((outside, ["IGST"]), (inside, ["CGST", "SGST"])):
			who = f"{self.buyer} {pin}"
			parties.save_party("customer", who, line="1 Road", city="City", pincode=pin)
			quote = estimates.save_estimate(who, self._line(1))
			bill = bills._bill(self._sell(qty=1, who=who, source=quote["name"])["name"])
			self.assertEqual([t["label"] for t in bill["taxes"]], taxes)
			self.assertEqual([t["label"] for t in estimates._paper(quote["name"])["taxes"]], taxes)
			self.assertEqual(bill["total"], 3540)
