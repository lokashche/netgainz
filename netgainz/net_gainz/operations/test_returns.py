# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Goods that come back, and bills cancelled.

Pinned: what comes back returns to stock and leaves the GST, the profit and the
customer's balance; the bill is cleared before any money goes back; credit kept for a
customer pays their next bill once; no more comes back than was sold; a refused return
changes nothing.
"""

import frappe
from frappe.utils import flt

from netgainz.net_gainz.operations import bills, orders, parties, returns
from netgainz.net_gainz.operations.test_orders import STAFF_USER, OrderCase


class TestReturns(OrderCase):
	def setUp(self):
		super().setUp()
		self._bill()
		self.buyer = f"RETT Buyer {self.tag}"

	def _sell(self, qty=4, paid=0, who=None, **kw):
		return bills.create_bill(
			who or self.buyer, [{"goods_item": self.backdrop, "qty": qty, "rate": 3000}], paid, "Cash", **kw
		)

	def _back(self, sale, qty, **kw):
		return returns.take_back(sale["name"], [{"line": sale["items"][0]["line"], "qty": qty}], **kw)

	def _row(self, sale):
		return next(r for r in bills.overview()["bills"] if r["name"] == sale["name"])

	def test_an_unpaid_bill_made_by_mistake_is_cancelled(self):
		before = parties.home()
		collected = self._collected()
		sale = self._sell()
		after = returns.take_back(sale["name"])
		self.assertTrue(after["cancelled"])
		self.assertEqual((after["balance"], after["paid"], after["returned"]), (0, 0, 14160))
		self.assertEqual(self._level().on_hand, 10)
		self.assertEqual((after["earned"]["revenue"], after["earned"]["goods_cost"]), (0, 0))
		self.assertEqual(self._collected(), collected)
		self.assertEqual(parties.home()["month"], before["month"])
		self.assertTrue(self._row(sale)["cancelled"])
		self.assertEqual(parties.customer(after["customer"])["owed"], 0)
		self._refused("already been returned", returns.take_back, sale["name"])

	def test_a_paid_bill_gives_the_money_back(self):
		before = parties.home()["today"]["received"]
		sale = self._sell(paid=14160)
		after = returns.take_back(sale["name"], payment_mode="UPI")
		self.assertEqual((after["balance"], after["paid"], after["credit"]), (0, 0, 0))
		self.assertEqual(after["notes"][0]["given_back"], 14160)
		self.assertAlmostEqual(parties.home()["today"]["received"], before)

	def test_part_of_a_bill_comes_back_and_only_what_was_sold(self):
		sale = self._sell(paid=14160)
		self._refused("only 4 can be returned", self._back, sale, 5)
		self._refused("whole number", self._back, sale, 1.5)
		self._refused("greater than zero", self._back, sale, -1)
		self._refused("quantity returned", self._back, sale, 0)
		self._refused("not on the invoice", returns.take_back, sale["name"], [{"line": "nope", "qty": 1}])
		after = self._back(sale, 1)
		self.assertFalse(after["cancelled"])
		self.assertEqual((after["items"][0]["returned"], after["paid"], after["returned"]), (1, 10620, 3540))
		self.assertEqual((after["earned"]["revenue"], after["earned"]["goods_cost"]), (9000, 6000))
		self.assertEqual(self._level().on_hand, 7)
		self._refused("only 3 can be returned", self._back, sale, 4)
		self.assertTrue(self._back(sale, 3)["cancelled"])
		self.assertEqual(self._level().on_hand, 10)

	def test_what_is_owed_is_cleared_before_money_goes_back(self):
		sale = self._sell(paid=5000)
		after = self._back(sale, 2)
		self.assertEqual((after["balance"], after["paid"]), (2080, 5000))
		self.assertEqual(after["notes"][0]["given_back"], 0)
		after = self._back(sale, 1)
		self.assertEqual((after["balance"], after["paid"]), (0, 3540))
		self.assertEqual(after["notes"][1]["given_back"], 1460)

	def test_the_discount_and_gst_go_back_in_the_same_share(self):
		sale = self._sell(discount=1000)
		self.assertEqual(sale["total"], 12980)
		self.assertEqual(self._back(sale, 1)["returned"], 3245)
		after = self._back(sale, 3)
		self.assertTrue(after["cancelled"])
		self.assertEqual((after["returned"], after["balance"]), (12980, 0))

	def test_paise_left_by_rounding_do_not_stay_owed(self):
		sale = bills.create_bill(
			self.buyer, [{"goods_item": self.backdrop, "qty": 3, "rate": 333.33}], 0, "Cash", discount=0.55
		)
		for _ in range(3):
			after = self._back(sale, 1)
		self.assertTrue(after["cancelled"])
		self.assertEqual((after["balance"], after["credit"]), (0, 0))

	def test_kept_credit_pays_the_next_bill_once(self):
		sale = self._sell(qty=2, paid=7080)
		after = self._back(sale, 1, money="keep")
		self.assertEqual((after["credit"], after["notes"][0]["held"]), (3540, 3540))
		self.assertEqual(parties.customer(after["customer"])["credit"], 3540)
		collected = self._collected()
		following = self._sell(qty=2, use_credit=1, paid_in_full=1)
		self.assertEqual((following["balance"], following["credit"], following["paid"]), (0, 0, 7080))
		self.assertAlmostEqual(self._collected() - collected, 3000)  # before GST
		self.assertEqual(sorted(flt(p["amount"]) for p in following["payments"]), [3540, 3540])
		self._refused("no credit balance", returns.use_credit, following["name"])
		# The paper already handed over does not change when the credit is used.
		self.assertEqual(bills._bill(sale["name"], after["note"])["held"], 3540)

	def test_more_credit_than_the_next_bill_needs(self):
		sale = self._sell(qty=3, paid=10620)
		self._back(sale, 2, money="keep")
		following = self._sell(qty=1, use_credit=1)
		self.assertEqual((following["balance"], following["credit"]), (0, 3540))
		later = self._sell(qty=1)
		self.assertEqual(returns.use_credit(later["name"])["balance"], 0)

	def test_kept_credit_can_be_handed_over_later(self):
		sale = self._sell(paid=14160)
		customer = self._back(sale, 1, money="keep")["customer"]
		self.assertEqual(returns.give_back(customer, "UPI")["given"], 3540)
		self.assertEqual(returns.credit_of(customer), 0)
		self._refused("no credit balance to refund", returns.give_back, customer)

	def test_a_walk_in_has_nobody_to_keep_credit_for(self):
		sale = self._sell(paid=14160, who=orders.WALK_IN)
		self._refused("cannot be kept for a walk-in", self._back, sale, 1, money="keep")
		self.assertEqual(self._back(sale, 1)["notes"][0]["given_back"], 3540)

	def test_only_the_owner_takes_goods_back(self):
		sale = self._sell()
		frappe.set_user(STAFF_USER)
		self.assertRaises(frappe.PermissionError, returns.take_back, sale["name"])
		self.assertRaises(frappe.PermissionError, returns.give_back, sale["customer"])
		self.assertIsNone(orders.get_order(sale["name"])["earned"])

	def test_one_tap_is_one_return(self):
		sale = self._sell()
		tap = frappe.generate_hash(length=12)
		self._back(sale, 1, request_id=tap)
		self._back(sale, 1, request_id=tap)
		self.assertEqual(orders.get_order(sale["name"])["returned"], 3540)

	def _worth(self):
		"""What the shelf is worth in the stock ledger, as it stands without any later job."""
		item = frappe.db.get_value("Goods Item", self.backdrop, "item")
		moves = frappe.db.sql(
			"SELECT SUM(stock_value_difference) FROM `tabStock Ledger Entry` WHERE item_code = %s AND is_cancelled = 0",
			item,
		)[0][0]
		return flt(self._level().value), flt(moves)

	def test_the_shelf_is_worth_the_same_after_a_return(self):
		first = self._sell(qty=3, discount=500)
		self._sell(qty=2)
		self.assertEqual(self._worth(), (10000, 10000))
		self._back(first, 2)
		self.assertEqual(self._worth(), (14000, 14000))
		later = self._sell(qty=1)
		self.assertEqual(self._worth(), (12000, 12000))
		self.assertEqual(later["earned"]["goods_cost"], 2000)
		returns.take_back(first["name"])
		returns.take_back(later["name"])
		self.assertEqual(self._worth(), (16000, 16000))
		self.assertFalse(
			frappe.db.exists(
				"Repost Item Valuation", {"docstatus": 1, "status": ["in", ["Queued", "In Progress"]]}
			)
		)

	def test_an_order_without_a_bill_has_nothing_to_take_back(self):
		self._refused("has no invoice", returns.take_back, self._order()["name"])

	def test_the_paper(self):
		sale = self._sell(paid=14160)
		after = self._back(sale, 1)
		paper = bills._bill(sale["name"])
		self.assertEqual((paper["total"], paper["returned"], paper["paid"]), (14160, 3540, 10620))
		note = bills._bill(sale["name"], after["note"])
		self.assertEqual((note["title"], note["against"].number), ("Credit Note", sale["bill_no"]))
		self.assertEqual((note["lines"][0]["qty"], note["total"], note["given_back"]), ("1", 3540, 3540))
		self.assertEqual([t["amount"] for t in note["taxes"]], [270, 270])
		self._refused("does not belong", bills.bill_html, self._sell(qty=1)["name"], after["note"])
