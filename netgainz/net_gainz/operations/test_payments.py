# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Correcting what was entered by mistake, and what a payment says about itself.

Pinned: a reversed payment is due again and stays listed with its reason; only the owner
reverses; a supplier bill leaves stock and the books only while it is unpaid and its items
are still here; a payment carries its own date and reference; the invoice shows the tax
rates, the tax table and every payment.
"""

import frappe
from frappe.utils import add_days, flt, getdate, today

from netgainz.net_gainz.operations import bills, orders, parties, payments, purchases, returns
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER, OrderCase


class TestPayments(OrderCase):
	def setUp(self):
		super().setUp()
		self.stocked = self._bill()["bill"]
		self.buyer = f"PAYT Buyer {self.tag}"

	def _sell(self, qty=4, paid=0, mode="Cash", **kw):
		return bills.create_bill(
			self.buyer, [{"goods_item": self.backdrop, "qty": qty, "rate": 3000}], paid, mode, **kw
		)

	def _undo(self, payment, reason="Wrong amount"):
		return payments.reverse(payment["name"], reason)

	# ---- payments from customers ------------------------------------------ #
	def test_a_reversed_payment_is_due_again_and_stays_listed(self):
		received = parties.home()["today"]["received"]
		sale = self._sell(paid=5000)
		first = sale["payments"][0]
		self._refused("Enter the reason", payments.reverse, first["name"], "  ")
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			self._undo(first)
		frappe.set_user(OWNER_USER)
		self._undo(first, "Typed <b>5000</b>")
		after = orders.get_order(sale["name"])
		self.assertEqual((after["balance"], after["paid"]), (14160, 0))
		row = after["payments"][0]
		self.assertEqual((row["reversed"], row["reason"], row["amount"]), (True, "Typed <b>5000</b>", 5000))
		self.assertAlmostEqual(parties.home()["today"]["received"], received)
		self._refused("already been reversed", self._undo, first)
		said = frappe.get_all(
			"Comment", {"reference_name": first["name"], "content": ["like", "Reversed%"]}, pluck="owner"
		)
		self.assertEqual(said, [OWNER_USER])
		self.assertNotIn("5,000.00", bills.bill_html(sale["name"]))
		self.assertEqual(bills.collect(sale["name"], 14160)["balance"], 0)

	def test_an_advance_is_reversed_before_and_after_delivery(self):
		order = self._order(advance=5000)
		self.assertEqual(len(order["payments"]), 1)
		self._undo(order["payments"][0])
		self.assertEqual(orders.get_order(order["name"])["paid"], 0)
		self.assertEqual(orders.deliver(order["name"], 0)["balance"], 14160)

		order = self._order(advance=5000)
		done = orders.deliver(order["name"], 0)
		self.assertEqual((done["balance"], len(done["payments"])), (9160, 1))
		self._undo(done["payments"][0])
		self.assertEqual(orders.get_order(order["name"])["balance"], 14160)

	def test_a_payment_already_refunded_stays(self):
		sale = self._sell(paid=14160)
		returns.take_back(sale["name"], [{"line": sale["items"][0]["line"], "qty": 1}])
		self._refused("refund or credit", self._undo, sale["payments"][0])

	def test_only_payments_this_screen_made(self):
		self._refused("Payment not found", payments.reverse, "nope", "x")
		loose = frappe.new_doc("Payment Entry")
		loose.update(
			{
				"payment_type": "Receive",
				"party_type": "Customer",
				"party": self._sell()["customer"],
				"company": self.company,
				"paid_amount": 100,
				"received_amount": 100,
				"paid_to": frappe.db.get_value("Company", self.company, "default_cash_account"),
				"target_exchange_rate": 1,
				"source_exchange_rate": 1,
			}
		)
		loose.insert()
		loose.submit()
		self._refused("membership or booking", payments.reverse, loose.name, "x")

	# ---- date and reference ------------------------------------------------ #
	def test_a_payment_keeps_its_own_date_and_reference(self):
		sale = self._sell()
		yesterday = add_days(today(), -1)
		after = bills.collect(sale["name"], 1000, "UPI", yesterday, " 4021  7788 ")
		row = after["payments"][0]
		self.assertEqual((str(row["date"]), row["reference"]), (yesterday, "4021 7788"))
		dates = frappe.get_all("GL Entry", {"voucher_no": row["name"]}, pluck="posting_date", distinct=True)
		self.assertEqual(dates, [getdate(yesterday)])
		# Nothing typed: the number kept for the bank is ours, so it is not shown as theirs.
		self.assertIsNone(bills.collect(sale["name"], 1000, "UPI")["payments"][1]["reference"])
		self._refused("cannot be in the future", bills.collect, sale["name"], 1, "Cash", add_days(today(), 1))
		self._refused("no financial year", bills.collect, sale["name"], 1, "Cash", "1990-01-01")
		parties.collect(after["customer"], 500, "Card", yesterday, "SLIP 9")
		last = [p for p in orders.get_order(sale["name"])["payments"] if p["reference"] == "SLIP 9"]
		self.assertEqual([flt(p["amount"]) for p in last], [500])
		paid_now = self._sell(qty=1, paid=3540, mode="UPI", reference="U-1")
		self.assertEqual(paid_now["payments"][0]["reference"], "U-1")

	# ---- suppliers --------------------------------------------------------- #
	def test_a_supplier_payment_is_reversed_then_the_bill_cancelled(self):
		owed = purchases.owed()
		number = purchases.get_bill(self.stocked)["bill_no"]
		purchases.pay(self.supplier, 3600, "UPI", self.stocked, add_days(today(), -1), "UTR 1")
		bill = purchases.get_bill(self.stocked)
		self.assertEqual((bill["balance"], bill["payments"][0]["reference"]), (20000, "UTR 1"))
		self._refused("Reverse the payment", purchases.cancel_bill, self.stocked, "Wrong quantity")
		self._undo(bill["payments"][0])
		self.assertAlmostEqual(purchases.owed(), owed)
		self._refused("already been entered", self._bill, bill_no=number)
		self._refused("Enter the reason", purchases.cancel_bill, self.stocked)
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			purchases.cancel_bill(self.stocked, "x")
		frappe.set_user(OWNER_USER)
		purchases.cancel_bill(self.stocked, "Wrong quantity")
		self.assertAlmostEqual(purchases.owed(), owed - 23600)
		self.assertEqual((self._level().on_hand, self._level().value), (0, 0))
		bill = purchases.get_bill(self.stocked)
		self.assertEqual(
			(bill["cancelled"], bill["balance"], bill["cancel_reason"]), (True, 0, "Wrong quantity")
		)
		self.assertTrue(
			next(b for b in purchases.overview()["bills"] if b["name"] == self.stocked)["cancelled"]
		)
		self.assertEqual(purchases.supplier(self.supplier)["owed"], 0)
		self._refused("already been cancelled", purchases.cancel_bill, self.stocked, "x")
		self._bill(bill_no=number)
		self.assertEqual(self._level().on_hand, 10)

	def test_a_bill_stays_once_its_items_are_reserved_or_sold(self):
		order = self._order(qty=4)
		self._refused("only 6 available", purchases.cancel_bill, self.stocked, "x")
		orders.deliver(order["name"], 0)
		self._refused("only 6 available", purchases.cancel_bill, self.stocked, "x")
		# Enough on the shelf again, but the 4 sold can only have come from this bill.
		self._bill()
		self._refused("already sold", purchases.cancel_bill, self.stocked, "x")
		self.assertEqual(self._level().on_hand, 16)
		self.assertFalse(purchases.get_bill(self.stocked)["cancelled"])

	def test_the_cost_of_a_later_sale_forgets_a_cancelled_bill(self):
		wrong = self._bill(cost=3000)["bill"]
		sale = self._sell(qty=2)
		self.assertEqual(sale["earned"]["goods_cost"], 5000)
		purchases.cancel_bill(wrong, "Entered twice")
		self.assertEqual(orders.get_order(sale["name"])["earned"]["goods_cost"], 4000)
		self.assertEqual((self._level().on_hand, self._level().value), (8, 16000))

	# ---- the invoice --------------------------------------------------------- #
	def test_the_invoice_shows_rates_tax_table_and_payments(self):
		sale = self._sell(paid=5000, mode="UPI", reference="UPI 77")
		paper = bills._bill(sale["name"])
		self.assertEqual(
			[(t["label"], t["rate"], t["amount"]) for t in paper["taxes"]],
			[("CGST", 9, 1080), ("SGST", 9, 1080)],
		)
		row = paper["tax_table"][0]
		self.assertEqual((len(paper["tax_table"]), row["taxable"], row["rate"]), (1, 12000, 18))
		self.assertEqual(row["tax"], {"CGST": 1080, "SGST": 1080})
		page = bills.bill_html(sale["name"])
		for words in (
			"CGST 9%",
			"Original for recipient",
			"Reverse charge: No",
			"UPI 77",
			"HSN/SAC",
			"Invoice date",
		):
			self.assertIn(words, page)
		self.assertIn(paper["place_of_supply"], page)
		self.assertRegex(paper["place_of_supply"], r"\(\d\d\)$")

	def test_the_invoice_and_credit_note_agree_after_a_return(self):
		sale = self._sell(paid=10000)
		after = returns.take_back(
			sale["name"], [{"line": sale["items"][0]["line"], "qty": 3}], reference="R-1"
		)
		paper = bills._bill(sale["name"])
		self.assertEqual(
			(paper["returned"], paper["refunded"], paper["paid"], paper["balance"]), (10620, 6460, 3540, 0)
		)
		received = sum(flt(p["amount"]) for p in paper["payments"])
		self.assertAlmostEqual(received - paper["refunded"] - paper["credited"], paper["paid"])
		note = after["notes"][0]["name"]
		self.assertIn(f"Less: credit note {note}", bills.bill_html(sale["name"]))
		page = bills.bill_html(sale["name"], note)
		self.assertIn("Taken off your invoice", page)
		self.assertIn("4,160.00", page)
