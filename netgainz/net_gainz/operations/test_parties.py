# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""People and money: who owes, who is owed, and the owner's day.

Pinned: a balance is the sum of the unpaid bills shown; money goes to the oldest bill
first and never past what is owed; paying a supplier clears the debt without becoming an
expense; the same tap sent twice is one entry; a count starts or corrects the stock.
"""

import frappe
from frappe.utils import add_days, flt, today

from netgainz.net_gainz.operations import bills, goods, orders, parties, purchases
from netgainz.net_gainz.operations.test_orders import STAFF_USER, OrderCase, _gstin


class TestParties(OrderCase):
	def setUp(self):
		super().setUp()
		self.who = f"PTYT Buyer {self.tag}"

	def _sell(self, qty=1, paid=0, who=None, **kw):
		return bills.create_bill(
			who or self.who, [{"goods_item": self.backdrop, "qty": qty, "rate": 3000}], paid, "Cash", **kw
		)

	def _customer(self):
		return next(c for c in parties.customers()["customers"] if c["customer_name"] == self.who)

	# ---- customers -------------------------------------------------------- #
	def test_a_customer_owes_the_sum_of_their_unpaid_bills(self):
		self._bill()
		first, second = self._sell(qty=1), self._sell(qty=2, paid=1000)
		self._order(qty=1, advance=500, customer=self.who)
		row = self._customer()
		self.assertEqual((row["owed"], row["bills"]), (9620, 2))
		page = parties.customer(row["name"])
		self.assertEqual(page["owed"], sum(b["balance"] for b in page["bills"]))
		self.assertEqual({b["name"] for b in page["bills"]}, {first["name"], second["name"]})
		self.assertEqual([o["paid"] for o in page["orders"]], [500])

	def test_money_goes_to_the_oldest_bill_first_and_never_too_much(self):
		self._bill()
		first, second = self._sell(qty=1), self._sell(qty=1)
		name = self._customer()["name"]
		self._refused("balance due of ₹7,080.00", parties.collect, name, 7081)
		self._refused("greater than zero", parties.collect, name, 0)
		self.assertEqual(parties.collect(name, 4000, "UPI")["owed"], 3080)
		self.assertEqual(orders.get_order(first["name"])["balance"], 0)
		paid = orders.get_order(second["name"])
		self.assertEqual(paid["balance"], 3080)
		self.assertEqual([(p.mode, flt(p.amount)) for p in paid["payments"]], [("UPI", 460)])

	def test_a_walk_in_neither_owes_nor_lends_a_gst_number(self):
		self._bill()
		self._refused("must be paid in full", self._sell, who=orders.WALK_IN, paid=100)
		self.assertEqual(self._sell(who=orders.WALK_IN, paid_in_full=1)["balance"], 0)
		self._refused(
			"Enter the customer's name",
			self._sell,
			who=orders.WALK_IN,
			paid_in_full=1,
			gstin=_gstin("33"),
			address={"line": "1 a", "city": "Chennai", "pincode": "600017"},
		)
		self.assertFalse(frappe.db.get_value("Customer", {"customer_name": orders.WALK_IN}, "gstin"))

	# ---- the lists ------------------------------------------------------- #
	def test_a_saved_customer_is_billed_by_name_alone(self):
		self._bill()
		gstin = _gstin("33")
		where = {"line": "1 Old Street", "city": "Chennai", "pincode": "600017"}
		saved = parties.save_party("customer", self.who, phone="9000000009", gstin=gstin, **where)
		listed = self._customer()
		self.assertEqual((listed["bills"], listed["owed"], listed["phone"]), (0, 0, "9000000009"))
		paper = bills.bill_html(self._sell()["name"])
		for text in (gstin, "1 Old Street", "600017"):
			self.assertIn(text, paper)
		self._refused("already exists", parties.save_party, "customer", self.who.upper())
		self._refused("address, city and PIN", parties.save_party, "customer", "PTYT X", gstin=gstin)
		self._refused("leave all three blank", parties.save_party, "customer", "PTYT X", city="Chennai")
		self._refused("for a walk-in customer", parties.save_party, "customer", orders.WALK_IN, phone="1")
		self.assertEqual(parties.customer(saved["name"])["address"], where)

	def test_correcting_a_customer_leaves_bills_already_made_alone(self):
		self._bill()
		gstin = _gstin("33")
		name = parties.save_party(
			"customer", self.who, gstin=gstin, line="1 Old Street", city="Chennai", pincode="600017"
		)["name"]
		old = self._sell()["name"]
		renamed = f"{self.who} and Sons"
		waiting = self._order(qty=1, customer=self.who)["name"]
		parties.save_party(
			"customer", renamed, name=name, gstin=gstin, line="2 New Road", city="Chennai", pincode="600018"
		)
		fresh = self._sell(who=renamed)["name"]
		self.assertIn("1 Old Street", bills.bill_html(old))
		self.assertIn("2 New Road", bills.bill_html(fresh))
		self.assertIn(renamed, bills.bill_html(fresh))
		self.assertNotIn(renamed, bills.bill_html(old))
		page = parties.customer(name)
		self.assertEqual((len(page["bills"]), page["customer_name"]), (2, renamed))
		self.assertEqual(orders.deliver(waiting)["status"], "Delivered")
		# Taking the GST number and address off again.
		parties.save_party("customer", renamed, name=name)
		self.assertNotIn(gstin, bills.bill_html(self._sell(who=renamed)["name"]))
		self.assertEqual(parties.customer(name)["address"], {})

	def test_a_supplier_is_saved_once_and_only_by_the_owner(self):
		title = f"PTYT Foundry {self.tag}"
		name = parties.save_party(
			"supplier",
			title,
			phone="9000000008",
			gstin=_gstin("08"),
			line="5 Fort Road",
			city="Jodhpur",
			pincode="342001",
		)["name"]
		self.assertIn(name, [s["name"] for s in purchases.overview()["suppliers"]])
		parties.save_party("supplier", f"{title} New", name=name, gstin=_gstin("08"))
		row = [{"goods_item": self.backdrop, "qty": 1, "unit_cost": 1000}]
		bill = purchases.add_bill(f"{title} New", row, "F-1")
		self.assertEqual((bill["gst"], purchases.supplier(name)["owed"]), (180, 1180))
		self._refused("already been entered", purchases.add_bill, f"{title} New", row, "F-1")
		# No GST number: the PIN code says which state.
		parties.save_party("supplier", f"{title} B", line="9 Market", city="Jaipur", pincode="302001")
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			parties.save_party("supplier", f"{title} C")
		parties.save_party("customer", self.who)

	# ---- one tap, one entry ------------------------------------------------ #
	def test_the_same_tap_sent_twice_is_one_entry(self):
		self._bill()
		tap = frappe.generate_hash(length=12)
		one, two = self._sell(request_id=tap), self._sell(request_id=tap)
		self.assertEqual((one["name"], self._level().on_hand), (two["name"], 9))
		name = self._customer()["name"]
		for _ in range(2):
			self.assertEqual(parties.collect(name, 1000, request_id=tap)["owed"], 2540)
		# A refused try is not remembered: put right, the same form can be sent again.
		other = frappe.generate_hash(length=12)
		self._refused("only 9 available", self._sell, qty=99, request_id=other)
		self.assertEqual(self._sell(qty=1, request_id=other)["status"], "Delivered")

	# ---- suppliers --------------------------------------------------------- #
	def _owed(self):
		return purchases.supplier(self.supplier)["owed"]

	def test_paying_a_supplier_clears_the_debt_and_is_no_expense(self):
		late, soon = self._bill(qty=1, bill_no="L"), None
		row = [{"goods_item": self.backdrop, "qty": 1, "unit_cost": 1000}]
		soon = purchases.add_bill(self.supplier, row, "S", None, due_date=add_days(today(), 3))
		self.assertEqual(self._owed(), 3540)
		expenses = frappe.db.count("Expense")
		listed = next(s for s in purchases.overview()["suppliers"] if s["name"] == self.supplier)
		self.assertEqual((listed["owed"], listed["due_date"]), (3540, str(add_days(today(), 3))))
		self._refused("balance due of ₹3,540.00", purchases.pay, self.supplier, 3541)
		self.assertEqual(purchases.pay(self.supplier, 1500)["owed"], 2040)
		self.assertEqual(purchases.get_bill(soon["bill"])["balance"], 0, "the one due first is paid first")
		self.assertEqual(purchases.get_bill(late["bill"])["balance"], 2040)
		purchases.pay(self.supplier, 2040, "Cash", late["bill"])
		self.assertEqual((self._owed(), frappe.db.count("Expense")), (0, expenses))
		entry = frappe.get_all(
			"GL Entry",
			{"against_voucher": late["bill"], "voucher_type": "Payment Entry", "is_cancelled": 0},
			["debit", "party"],
		)
		self.assertEqual(
			{(flt(e.debit), e.party) for e in entry}, {(320.0, self.supplier), (2040.0, self.supplier)}
		)

	def test_a_bill_is_due_in_45_days_unless_it_says_otherwise(self):
		bill = purchases.get_bill(self._bill()["bill"])
		self.assertEqual((bill["days_left"], bill["gst"], len(bill["items"])), (45, 3600, 1))

	def test_two_prices_need_two_names_and_packing_is_not_stock(self):
		rows = [
			{"goods_item": f"PTYT Iron {self.tag}", "qty": 7, "unit_cost": 400},
			{"goods_item": f"ptyt iron {self.tag}", "qty": 3, "unit_cost": 300},
		]
		hsn = frappe.db.get_value("Goods Item", self.backdrop, "gst_hsn_code")
		shared = {"gst_rate": 18, "gst_hsn_code": hsn}
		self._refused("at two cost prices", purchases.add_bill, self.supplier, rows, "P", None, None, shared)
		pack = f"PTYT Packing {self.tag}"
		rows[0]["sell_price"] = 900
		rows[1] = {"goods_item": pack, "qty": 1, "unit_cost": 165, "not_for_sale": 1}
		self.assertEqual(purchases.add_bill(self.supplier, rows, "P", None, None, shared)["goods_cost"], 2965)
		self.assertEqual(frappe.db.get_value("Goods Item", pack, "track_stock"), 0)
		self.assertEqual(frappe.db.get_value("Goods Item", rows[0]["goods_item"], "sell_price"), 900)
		self.assertEqual(goods.levels([pack])[pack].on_hand, 0)

	# ---- counting ---------------------------------------------------------- #
	def test_what_is_already_on_the_shelf_can_be_counted_in_and_corrected(self):
		self._refused("Enter the cost price", goods.set_count, self.backdrop, 5)
		self.assertEqual(goods.set_count(self.backdrop, 5, 2000)["on_hand"], 5)
		self.assertEqual(self._level().value, 10000)
		sale = self._sell(qty=1, paid_in_full=1)
		self.assertEqual(sale["earned"]["left"], 1000)
		self.assertEqual(goods.set_count(self.backdrop, 3)["on_hand"], 3)
		self.assertEqual(self._level().value, 6000)
		self.assertEqual(goods.set_count(self.backdrop, 0)["on_hand"], 0)
		self._refused("whole number", goods.set_count, self.backdrop, 1.5)

	# ---- the day ----------------------------------------------------------- #
	def test_home_counts_money_received_and_hides_suppliers_from_staff(self):
		before = parties.home()
		self._bill()
		self._sell(qty=1, paid=1000)
		self._order(qty=1, advance=500)
		after = parties.home()
		diff = lambda *path: _at(after, path) - _at(before, path)  # noqa: E731
		self.assertAlmostEqual(diff("today", "sold"), 3540)
		self.assertAlmostEqual(diff("today", "received"), 1500)
		self.assertAlmostEqual(diff("collect", "amount"), 2540)
		self.assertAlmostEqual(diff("pay", "amount"), 23600)
		self.assertEqual(diff("deliver", "orders"), 1)
		frappe.set_user(STAFF_USER)
		self.assertIsNone(parties.home()["pay"])
		parties.collect(self._customer()["name"], 40)
		for call in (
			purchases.overview,
			lambda: purchases.supplier(self.supplier),
			lambda: purchases.pay(self.supplier, 1),
			lambda: goods.set_count(self.backdrop, 1),
		):
			with self.assertRaises(frappe.PermissionError):
				call()


def _at(data, path):
	for key in path:
		data = data[key]
	return data
