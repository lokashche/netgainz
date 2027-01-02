# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Bills: a sale recorded in one step, and the invoice handed to the customer.

Pinned: one action sells, invoices and takes the money, or does nothing at all; GST is
split by where the buyer is registered; a typed item bills without touching stock and
its unknown cost is said so; what is owed can be collected, and never more than that.
"""

import frappe
from frappe.utils import flt

from netgainz.net_gainz.operations import bills, goods, orders, payments, purchases
from netgainz.net_gainz.operations.test_orders import STAFF_USER, OrderCase, _gstin

# One real city and PIN code for each GST state the tests bill to.
PLACES = {
	"24": {"line": "8 Test Marg", "city": "Ahmedabad", "pincode": "380015"},
	"29": {"line": "4 Sample Street", "city": "Bengaluru", "pincode": "560001"},
	"33": {"line": "12 Example Road", "city": "Chennai", "pincode": "600017"},
}


class TestBills(OrderCase):
	def _sell(self, qty=4, paid=0, who=None, goods_item=None, rate=3000, **kw):
		return bills.create_bill(
			who or f"BILT Buyer {self.tag}",
			[{"goods_item": goods_item or self.backdrop, "qty": qty, "rate": rate}],
			paid,
			"Cash",
			**kw,
		)

	def _typed(self, price=2000):
		return goods.save_goods(f"BILT Setup {self.tag}", price, 18, "998596", track_stock=0)["name"]

	def test_one_step_sells_invoices_and_takes_the_money(self):
		self._bill()
		before = bills.overview()
		sale = self._sell(paid=14160)
		self.assertEqual((sale["status"], sale["balance"], sale["gst"]), ("Delivered", 0, 2160))
		self.assertEqual(self._level().on_hand, 6)
		after = bills.overview()
		self.assertAlmostEqual(after["today"]["billed"] - before["today"]["billed"], 14160)
		self.assertAlmostEqual(after["month"]["collected"] - before["month"]["collected"], 14160)
		self.assertAlmostEqual(after["days"][-1]["billed"], after["today"]["billed"])
		self.assertEqual(after["bills"][0]["bill_no"], sale["bill_no"])

	def test_every_customer_and_supplier_can_be_picked(self):
		"""However many there are, and the ones used lately are marked so they come first."""
		names = [f"BILT Many {self.tag} {i:04}" for i in range(520)]
		frappe.db.bulk_insert("Customer", ["name", "customer_name"], [(n, n) for n in names])
		self._bill()
		sale = self._sell()
		found = {c.customer_name: c for c in bills.bill_options()["customers"]}
		self.assertTrue(set(names) <= set(found))
		self.assertTrue(found[sale["customer_name"]].last)
		self.assertIsNone(found[names[0]].last)
		used = frappe.db.get_value("Purchase Invoice", {"docstatus": 1}, "supplier", order_by="creation desc")
		self.assertTrue(next(s for s in purchases.list_suppliers() if s.name == used).last)

	def test_a_refused_bill_leaves_nothing_behind(self):
		self._bill()
		self._refused("only 10 available", self._sell, qty=11)
		self._refused("cannot be more than the balance due", self._sell, paid=99999)
		self.assertEqual((self._level().on_hand, self._level().promised), (10, 0))
		self.assertFalse(frappe.db.exists("Customer Order", {"customer_name": f"BILT Buyer {self.tag}"}))

	def test_what_is_owed_is_collected_and_no_more(self):
		self._bill()
		sale = self._sell(paid=5000)
		self.assertEqual(sale["balance"], 9160)
		self._refused("balance due of ₹9,160.00", bills.collect, sale["name"], 9161)
		self._refused("greater than zero", bills.collect, sale["name"], 0)
		self.assertEqual(bills.collect(sale["name"], 4000)["balance"], 5160)
		self.assertEqual(bills.collect(sale["name"], 5160, "UPI")["balance"], 0)
		order = self._order(qty=1)
		self._refused("Create the invoice before", bills.collect, order["name"], 100)

	def test_gst_follows_where_the_buyer_is_registered(self):
		home = self.gstin[:2]
		away, state = ("33", "Tamil Nadu") if home == "29" else ("29", "Karnataka")
		self._bill()
		near = self._sell(qty=1, who=f"BILT Near {self.tag}", gstin=_gstin(home), address=PLACES[home])
		far = self._sell(qty=1, who=f"BILT Far {self.tag}", gstin=_gstin(away), address=PLACES[away])
		self.assertEqual(
			bills._bill(near["name"])["taxes"],
			[
				{"label": "CGST", "amount": 270.0, "rate": 9.0},
				{"label": "SGST", "amount": 270.0, "rate": 9.0},
			],
		)
		paper = bills._bill(far["name"])
		self.assertEqual(paper["taxes"], [{"label": "IGST", "amount": 540.0, "rate": 18.0}])
		self.assertEqual(
			(paper["place_of_supply"], paper["total"]), (f"{state} ({away})".replace(" ", "\u00a0"), 3540)
		)
		# The number is remembered: the next bill needs only the name.
		again = self._sell(qty=1, who=f"BILT Far {self.tag}")
		self.assertEqual(bills._bill(again["name"])["buyer"]["gstin"], _gstin(away))

	def test_a_gst_number_needs_to_be_right_and_have_an_address(self):
		self._bill()
		self._refused("Invalid GSTIN", self._sell, gstin="33ABC", address=PLACES["33"])
		wrong = {**PLACES["33"], "pincode": "110001"}
		self._refused("110001 is not in Tamil Nadu", self._sell, gstin=_gstin("33"), address=wrong)
		self._refused("address, city and PIN code", self._sell, gstin=_gstin("33"))
		self.assertEqual(self._level().promised, 0)

	def test_a_typed_item_bills_without_stock_and_owns_up_to_its_cost(self):
		item = self._typed()
		sale = self._sell(qty=2, goods_item=item, rate=2000)
		self.assertEqual((sale["total"], sale["gst"]), (4720, 720))
		self.assertEqual(sale["earned"]["cost_unknown"], [item])
		self.assertFalse(frappe.db.exists("Stock Ledger Entry", {"voucher_no": sale["bill_no"]}))
		self._refused("HSN/SAC code", goods.save_goods, f"BILT None {self.tag}", 10, 18, "")
		self._refused("not a valid HSN/SAC code", goods.save_goods, f"BILT Bad {self.tag}", 10, 18, "000000")
		self._refused("already exists", goods.save_goods, item, 10, 18, "998596")

	def test_the_paper_adds_up_and_cannot_carry_code(self):
		self._bill()
		sale = self._sell(paid=5000)
		# Frappe refuses < and > in a new name now; one saved earlier must still print safely.
		frappe.db.set_value("Customer Order", sale["name"], "customer_name", f"<b>BILT</b> & Sons {self.tag}")
		paper = bills._bill(sale["name"])
		self.assertAlmostEqual(paper["taxable"] + sum(t["amount"] for t in paper["taxes"]), paper["total"])
		self.assertAlmostEqual(sum(flt(line["total"]) for line in paper["lines"]), paper["subtotal"])
		self.assertLessEqual(len(paper["number"]), 16)
		html = bills.bill_html(sale["name"])
		self.assertNotIn("<b>BILT", html)
		for words in ("Tax Invoice", self.gstin, "14,160.00", "9,160.00", "Balance due", "Rupees"):
			self.assertIn(words, html)
		bills.bill_pdf(sale["name"])
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		self.assertEqual(frappe.local.response.filename, f"{sale['bill_no']}.pdf")
		self._refused("has no invoice yet", bills.bill_html, self._order(qty=1)["name"])

	def test_a_discount_comes_off_before_gst(self):
		"""Their own paper: lines, less a round sum, then GST on the rest."""
		self._bill()
		sale = self._sell(qty=4, discount=800, paid_in_full=1)
		self.assertEqual((sale["discount"], sale["gst"], sale["total"]), (800, 2016, 13216))
		self.assertEqual((sale["balance"], sale["earned"]["revenue"]), (0, 11200))
		paper = bills._bill(sale["name"])
		self.assertEqual((paper["subtotal"], paper["discount"], paper["taxable"]), (12000, 800, 11200))
		self.assertIn("-800.00", bills.bill_html(sale["name"]))
		self.assertNotIn("%", bills.bill_html(sale["name"]).split("Discount")[1][:20])
		tenth = self._sell(qty=1, discount=300, paid_in_full=1)
		self.assertIn("Discount 10%", bills.bill_html(tenth["name"]))
		self._refused("less than the subtotal", self._sell, qty=1, discount=3000)
		self._refused("cannot be negative", self._sell, qty=1, discount=-1)

	def test_paid_in_full_is_exact_when_gst_ends_in_paise(self):
		self._bill()
		for rate in (333.33, 99.99, 1047.77):
			self.assertEqual(self._sell(qty=1, rate=rate, discount=7.77, paid_in_full=1)["balance"], 0)

	def test_rupees_are_grouped_the_indian_way(self):
		for value, text in ((0, "0.00"), (999, "999.00"), (1000, "1,000.00"), (1234567.5, "12,34,567.50")):
			self.assertEqual(payments.money(value), text)

	def test_staff_bill_and_collect_but_outsiders_cannot(self):
		self._bill()
		frappe.set_user(STAFF_USER)
		sale = self._sell(paid=1000)
		self.assertIsNone(sale["earned"])
		self.assertEqual(bills.collect(sale["name"], 13160)["balance"], 0)
		self.assertIn("Tax Invoice", bills.bill_html(sale["name"]))
		frappe.set_user("Guest")
		for call in (
			bills.overview,
			bills.bill_options,
			lambda: bills.bill_html(sale["name"]),
			lambda: orders.get_order(sale["name"]),
			lambda: bills.collect(sale["name"], 1),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
