# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Where the goods go, and where the buyer is.

Pinned: a delivery address is for its own sale only, and is carried from the order to its
invoice and to a corrected one; without a GSTIN it decides the state the goods are sold to;
and a GST invoice of ₹50,000 or more, before GST, is never made without the buyer's address.
"""

import frappe

from netgainz.net_gainz.operations import bills, estimates, orders, parties, returns
from netgainz.net_gainz.operations.test_bills import PLACES
from netgainz.net_gainz.operations.test_estimates import EstimateCase
from netgainz.net_gainz.operations.test_orders import _gstin

STATES = {"24": "Gujarat", "29": "Karnataka", "33": "Tamil Nadu"}


class DeliveryCase(EstimateCase):
	def setUp(self):
		super().setUp()
		home = self.gstin[:2]
		if home not in PLACES:
			self.skipTest("no address is listed for the state of this test company")
		self.own = PLACES[home]
		self.hall = {**self.own, "line": f"Hall 2, Flyover Road {self.tag}"}
		code = next(c for c in PLACES if c != home)
		self.away, self.state = PLACES[code], f"{STATES[code]} ({code})".replace(" ", "\u00a0")

	def _save(self, who=None, **kw):
		return parties.save_party("customer", who or self.buyer, **{**self.own, **kw})["name"]

	def _paper(self, sale):
		paper = bills._bill(sale["name"])
		return paper, [t["label"] for t in paper["taxes"]]


class TestDelivery(DeliveryCase):
	def test_it_is_printed_and_is_for_one_sale_only(self):
		self._save()
		sale = self._sell(qty=1, delivery=frappe.as_json(self.hall))
		self.assertEqual({k: sale["delivery"][k] for k in self.hall}, self.hall)
		page = bills.bill_html(sale["name"])
		for text in ("Deliver to", self.hall["line"], self.own["line"]):
			self.assertIn(text, page)
		for delivery in (None, {}, {"line": " ", "city": "", "pincode": None}, self.own):
			after = self._sell(qty=1, delivery=delivery)
			self.assertIsNone(after["delivery"])
			self.assertNotIn("Deliver to", bills.bill_html(after["name"]))
		# The same hall again is the same record.
		self._sell(qty=1, delivery=self.hall)
		self.assertEqual(frappe.db.count("Address", {"address_line1": self.hall["line"]}), 1)

	def test_without_a_gstin_it_decides_the_state(self):
		self._save()
		paper, taxes = self._paper(self._sell(qty=1, delivery=self.away))
		self.assertEqual((taxes, paper["place_of_supply"], paper["total"]), (["IGST"], self.state, 3540))
		self.assertIn(self.state, paper["deliver"][-1])
		# Nobody's address is known but the hall's, which is not taken for the customer's.
		new = self._sell(qty=1, who=f"{self.buyer} New", delivery=self.away)
		paper, taxes = self._paper(new)
		self.assertEqual((taxes, paper["buyer"]["lines"]), (["IGST"], []))
		paper, taxes = self._paper(self._sell(qty=1, who=f"{self.buyer} New"))
		self.assertEqual((taxes, paper["deliver"], paper["buyer"]["lines"]), (["CGST", "SGST"], [], []))

	def test_a_pin_code_shared_by_two_states(self):
		"""605 is both Puducherry and Tamil Nadu: the city tells them apart."""
		for city in ("Puducherry", "Pondicherry"):
			sale = self._sell(qty=1, delivery={"line": "Beach Hall", "city": city, "pincode": "605001"})
			self.assertEqual(sale["delivery"]["state"], "Puducherry")
			self.assertEqual(self._paper(sale)[1], ["IGST"])
		sale = self._sell(qty=1, delivery={"line": "Hall", "city": "Villupuram", "pincode": "605602"})
		if self.gstin[:2] == "33":
			self.assertEqual(
				(sale["delivery"]["state"], self._paper(sale)[1]), ("Tamil Nadu", ["CGST", "SGST"])
			)

	def test_with_a_gstin_the_gstin_decides(self):
		self._save(gstin=_gstin(self.gstin[:2]))
		paper, taxes = self._paper(self._sell(qty=1, delivery=self.away))
		self.assertEqual(taxes, ["CGST", "SGST"])
		self.assertIn(self.away["line"], paper["deliver"])
		self.assertNotEqual(paper["place_of_supply"], self.state)

	def test_what_is_refused(self):
		half = {"line": "Hall 2", "city": "", "pincode": ""}
		self._refused("leave all three blank", self._sell, qty=1, delivery=half)
		self._refused("6-digit PIN code", self._sell, qty=1, delivery={**self.hall, "pincode": "6000"})
		self._refused(
			"Select a customer", self._sell, qty=1, who=orders.WALK_IN, paid_in_full=1, delivery=self.hall
		)
		self.assertFalse(frappe.db.exists("Address", {"address_line1": self.hall["line"]}))

	def test_an_order_takes_it_to_its_invoice(self):
		self._save()
		order = self._order(qty=2, customer=self.buyer, delivery=self.hall)
		self.assertEqual(order["delivery"]["line"], self.hall["line"])
		change = lambda **kw: orders.change_order(order["name"], self._line(1), **kw)  # noqa: E731
		self.assertEqual(change()["delivery"]["line"], self.hall["line"])
		self.assertIsNone(change(delivery={})["delivery"])
		self._refused("another state changes the GST", change, delivery=self.away)
		other = {**self.hall, "line": f"Hall 9 {self.tag}"}
		self.assertEqual(change(delivery=other)["delivery"]["line"], other["line"])
		paper, _taxes = self._paper(orders.deliver(order["name"]))
		self.assertEqual(paper["deliver"][0], other["line"])

	def test_a_corrected_invoice_goes_to_the_same_place(self):
		self._save()
		sale = self._sell(qty=2, delivery=self.away)
		new = bills.correct_bill(sale["name"], self._line(1), "Wrong quantity")
		self.assertEqual(new["delivery"], sale["delivery"])
		self.assertEqual(self._paper(new)[1], ["IGST"])
		own = bills.correct_bill(new["name"], self._line(1), "Collected at the shop", delivery={})
		self.assertIsNone(own["delivery"])
		self.assertEqual(self._paper(own)[1], ["CGST", "SGST"])
		# The credit note is about the same sale, in the same state, and sends nothing anywhere.
		note = bills._bill(sale["name"], orders.get_order(sale["name"])["notes"][0]["name"])
		self.assertEqual((note["place_of_supply"], note["deliver"]), (self.state, []))

	def test_a_draft_keeps_it_as_typed(self):
		half = {"line": "Hall 2", "city": "", "pincode": "6000"}
		self._draft(customer_name=self.buyer, delivery=half)
		self.assertEqual(estimates.get(self.draft)["delivery"], half)
		self._draft(customer_name=self.buyer)
		self.assertIsNone(estimates.get(self.draft)["delivery"])


class TestLargeInvoice(DeliveryCase):
	def _big(self, rate=50000, **kw):
		return bills.create_bill(self.buyer, self._line(1, rate), 0, "Cash", **kw)

	def test_it_needs_the_buyers_address(self):
		options = bills.bill_options()
		self.assertEqual(options["address_from"], 50000)
		self._refused("Add the address in the details of", self._big)
		# Where it is delivered is not where the buyer is.
		self._refused("Add the address in the details of", self._big, delivery=self.hall)
		self._refused(
			"Select a customer with an address",
			bills.create_bill,
			orders.WALK_IN,
			self._line(1, 50000),
			paid_in_full=1,
		)
		self.assertEqual(self._level().on_hand, 10)
		# It is the value before GST, after the discount.
		self.assertEqual(self._big(49999.99)["status"], "Delivered")
		self.assertEqual(self._big(50001, discount=2)["status"], "Delivered")
		customer = frappe.db.get_value("Customer", {"customer_name": self.buyer})
		listed = lambda: next(c for c in bills.bill_options()["customers"] if c.name == customer)  # noqa: E731
		self.assertFalse(listed().addressed)
		self._save(name=customer)
		self.assertTrue(listed().addressed)
		self.assertIn(self.own["line"], bills.bill_html(self._big()["name"]))

	def test_an_order_that_grows_needs_it_too(self):
		order = self._order(qty=1, customer=self.buyer)
		grow = lambda: orders.change_order(order["name"], self._line(2, 30000))  # noqa: E731
		self._refused("Add the address in the details of", grow)
		# The address may be in another state: the invoice then says so, and charges IGST.
		self._save(name=order["customer"], **self.away)
		self.assertEqual(grow()["total"], 70800)
		sale = orders.deliver(order["name"])
		paper, taxes = self._paper(sale)
		self.assertEqual((taxes, paper["place_of_supply"]), (["IGST"], self.state))
		self.assertEqual((paper["total"], sale["total"], sale["balance"]), (70800, 70800, 70800))
		self.assertIn(self.away["line"], paper["buyer"]["lines"])

	def test_an_order_from_before_the_rule_is_invoiced_once_it_has_one(self):
		self._save()
		order = self._order(qty=4, customer=self.buyer)
		frappe.db.set_value(
			"Sales Order", {"customer": order["customer"]}, {"customer_address": None, "net_total": 60000}
		)
		parties.save_party("customer", self.buyer, name=order["customer"])
		self._refused("Add the address in the details of", orders.deliver, order["name"])
		self.assertEqual(orders.get_order(order["name"])["status"], "Confirmed")
		self._save(name=order["customer"])
		self.assertEqual(orders.deliver(order["name"])["status"], "Delivered")


class TestCreditNote(DeliveryCase):
	def test_it_says_where_the_money_went(self):
		sale = self._sell(qty=2, paid=7080)
		line = sale["items"][0]["line"]
		first = returns.take_back(
			sale["name"], [{"line": line, "qty": 1}], payment_mode="UPI", reference="R-9"
		)
		paper = bills._bill(sale["name"], first["note"])
		self.assertEqual(
			[(p["mode"], p["reference"], p["amount"]) for p in paper["payments"]], [("UPI", "R-9", 3540)]
		)
		page = bills.bill_html(sale["name"], first["note"])
		for text in ("Credit to", "Total credit", "Paid back to you", "UPI ref. no. R-9"):
			self.assertIn(text, page)
		for text in ("Goods received by", "Bill to", "Thank you", "Refunded"):
			self.assertNotIn(text, page)
		second = returns.take_back(sale["name"], [{"line": line, "qty": 1}], money="keep")
		self.assertIn("Kept as credit for your next purchase", bills.bill_html(sale["name"], second["note"]))
