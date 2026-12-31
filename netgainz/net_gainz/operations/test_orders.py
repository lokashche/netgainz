# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Selling goods from stock on an order.

One story runs through this file: 10 pieces come in at 2,000, 4 are ordered at 3,000
before GST, 14,160 with it,
with 5,000 paid ahead, they are delivered for the other 9,160, and the van costs 900.
The order earns 3,100. Pinned:

* a supplier's bill puts goods in stock at cost, its GST apart, and is owed in full;
* a confirmed order promises its goods, so nobody else can be sold them;
* an advance is not income until delivery, and only pays for its own order;
* delivery books income and the cost of those goods, once;
* what is left comes from the books, and only the owner sees cost.

Figures are asserted on goods this module made, or as a before / after difference.
"""

import frappe
from frappe.tests.utils import FrappeTestCase, change_settings
from frappe.utils import add_days, flt, get_first_day, get_last_day, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates
from netgainz.net_gainz.operations import goods, orders, purchases
from netgainz.net_gainz.profit_first import accounts as pf_accounts

OWNER_USER = "ordt-owner@example.com"
STAFF_USER = "ordt-staff@example.com"


def _gstin(state):
	"""A made-up GST number in ``state``, with the right check digit."""
	first = f"{state}BBBBB0000B1Z"
	digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
	total = 0
	for i, ch in enumerate(first):
		value = digits.index(ch) * (2 if i % 2 else 1)
		total += value // 36 + value % 36
	return first + digits[(36 - total % 36) % 36]


class OrderCase(FrappeTestCase):
	"""A business, a supplier and one thing to sell; shared with the billing tests."""

	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		self.company = pf_accounts.default_company()
		self.gstin = frappe.db.get_value("Company", self.company, "gstin")
		if not self.gstin or 18.0 not in billable_tax_rates(self.company):
			self.skipTest("this test company cannot bill GST at 18 percent")
		self._user(OWNER_USER, permissions.GYM_OWNER)
		self._user(STAFF_USER, permissions.GYM_STAFF)
		self.tag = frappe.generate_hash(length=6)
		self.supplier = self._supplier()
		self.backdrop = self._goods("Backdrop", 3000)

	# ---- helpers --------------------------------------------------------- #
	def _user(self, email, role):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": email.split("@")[0],
					"send_welcome_email": 0,
					"roles": [{"role": role}],
				}
			).insert(ignore_permissions=True)

	def _address(self, doctype, name, gstin):
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": name,
				"address_type": "Billing",
				"address_line1": "1 Test Street",
				"city": "Chennai",
				"state": frappe.db.get_value("Address", {"gstin": self.gstin}, "state") or "Tamil Nadu",
				"pincode": frappe.db.get_value("Address", {"gstin": self.gstin}, "pincode") or "600001",
				"country": "India",
				"gst_category": "Registered Regular",
				"gstin": gstin,
				"is_primary_address": 1,
				"is_your_company_address": int(doctype == "Company"),
				"links": [{"link_doctype": doctype, "link_name": name}],
			}
		).insert(ignore_permissions=True)

	def _supplier(self):
		from frappe.contacts.doctype.address.address import get_default_address

		ours = get_default_address("Company", self.company)
		if ours:
			# A test company can have two of the same rank, and the database then gives either.
			frappe.db.set_value("Address", ours, "is_primary_address", 1)
		else:
			self._address("Company", self.company, self.gstin)
		name = (
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": f"ORDT Decor {self.tag}",
					"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}),
					"gst_category": "Registered Regular",
					"gstin": _gstin(self.gstin[:2]),
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		self._address("Supplier", name, _gstin(self.gstin[:2]))
		return name

	def _goods(self, label, price):
		hsn = frappe.db.get_value("GST HSN Code", {"name": ["like", "6702%"]})
		return goods.save_goods(f"ORDT {label} {self.tag}", price, 18, hsn)["name"]

	def _bill(self, qty=10, cost=2000, bill_no=None):
		return purchases.add_bill(
			self.supplier,
			[{"goods_item": self.backdrop, "qty": qty, "unit_cost": cost}],
			bill_no or frappe.generate_hash(length=8),
		)

	def _order(self, qty=4, advance=0, customer=None, **kw):
		return orders.create_order(
			customer or f"ORDT Planner {self.tag}",
			[{"goods_item": self.backdrop, "qty": qty, "rate": 3000}],
			advance=advance,
			payment_mode="Cash",
			**kw,
		)

	def _level(self):
		return goods.levels([self.backdrop])[self.backdrop]

	def _collected(self):
		return billing.gym_collected_paise(get_first_day(today()), get_last_day(today())) / 100

	def _refused(self, words, fn, *args, **kw):
		with self.assertRaises(frappe.ValidationError) as caught:
			fn(*args, **kw)
		self.assertIn(words, str(caught.exception))


class TestOrders(OrderCase):
	# ---- the story ------------------------------------------------------- #
	def test_the_whole_story_as_the_owner(self):
		frappe.set_user(OWNER_USER)
		owed_before, income_before = purchases.owed(), self._collected()

		bill = self._bill()
		self.assertEqual((bill["goods_cost"], bill["gst"], bill["owed"]), (20000, 3600, 23600))
		self.assertAlmostEqual(purchases.owed() - owed_before, 23600)
		self.assertEqual(self._level().value, 20000)

		order = self._order(advance=5000)
		self.assertEqual((order["total"], order["paid"], order["balance"]), (14160, 5000, 9160))
		stock = self._level()
		self.assertEqual((stock.on_hand, stock.promised, stock.free), (10, 4, 6))
		self.assertAlmostEqual(self._collected(), income_before)

		done = orders.deliver(order["name"], 9160, "Cash")
		self.assertEqual((done["status"], done["balance"], done["gst"]), ("Delivered", 0, 2160))
		self.assertEqual((done["earned"]["revenue"], done["earned"]["goods_cost"]), (12000, 8000))
		stock = self._level()
		self.assertEqual((stock.on_hand, stock.promised, stock.free, stock.value), (6, 0, 6, 12000))
		self.assertAlmostEqual(self._collected() - income_before, 12000)

		self.assertEqual(orders.add_cost(order["name"], 900)["earned"]["left"], 3100)

	def test_the_books_carry_income_and_cost_and_balance(self):
		self._bill()
		order = self._order()
		orders.deliver(order["name"], 0)
		invoice = frappe.db.get_value("Customer Order", order["name"], "sales_invoice")
		rows = frappe.get_all(
			"GL Entry", {"voucher_no": invoice, "is_cancelled": 0}, ["account", "debit", "credit"]
		)
		self.assertAlmostEqual(sum(flt(r.debit) - flt(r.credit) for r in rows), 0)
		self.assertEqual(sum(flt(r.credit) for r in rows if r.account.startswith("Goods Sales")), 12000)
		self.assertEqual(sum(flt(r.debit) for r in rows if flt(r.debit) == 8000), 8000)

	def test_a_delivery_cost_belongs_to_the_sale_and_reaches_the_ledger(self):
		self._bill()
		order = self._order()
		orders.deliver(order["name"], 14160)
		orders.add_cost(order["name"], 900)
		expense = frappe.get_all(
			"Expense", {"customer_order": order["name"]}, ["side", "journal_entry", "notes"]
		)
		self.assertEqual(len(expense), 1)
		self.assertEqual(expense[0].side, "Sale")
		self.assertTrue(expense[0].journal_entry)

	# ---- promises -------------------------------------------------------- #
	def test_promised_goods_cannot_be_sold_to_someone_else(self):
		self._bill()
		self._order(qty=4)
		self._refused("only 6 available, 7 required", self._order, qty=7, customer="ORDT Someone Else")
		self.assertEqual(self._order(qty=6, customer="ORDT Someone Else")["status"], "Confirmed")
		self.assertEqual(self._level().free, 0)

	def test_the_same_goods_on_two_lines_are_counted_together(self):
		self._bill()
		line = {"goods_item": self.backdrop, "qty": 6}
		self._refused(
			"only 10 available, 12 required",
			orders.create_order,
			"ORDT Two Lines",
			[{**line, "rate": 3000}, {**line, "rate": 2500}],
		)

	# ---- money ----------------------------------------------------------- #
	def test_an_advance_pays_only_for_its_own_order(self):
		self._bill()
		first = self._order(qty=4)
		other = self._order(qty=1, advance=1000)
		self.assertEqual(orders.deliver(first["name"], 0)["balance"], 14160)
		self.assertEqual(orders.get_order(other["name"])["paid"], 1000)

	def test_part_paid_on_delivery_leaves_the_rest_to_collect(self):
		self._bill()
		order = self._order(advance=5000)
		done = orders.deliver(order["name"], 4000)
		self.assertEqual((done["paid"], done["balance"]), (9000, 5160))

	def test_too_much_money_is_refused_and_leaves_nothing_behind(self):
		self._bill()
		self._refused("cannot be more than the order total", self._order, advance=20000)
		self.assertEqual(self._level().promised, 0)
		order = self._order(advance=5000)
		self._refused("cannot be more than the balance due", orders.deliver, order["name"], 9999)
		self.assertEqual(orders.get_order(order["name"])["status"], "Confirmed")
		self.assertEqual(self._level().on_hand, 10)

	# ---- refusals -------------------------------------------------------- #
	def test_an_order_is_delivered_once(self):
		self._bill()
		order = self._order()
		orders.deliver(order["name"], 0)
		self._refused("already been delivered", orders.deliver, order["name"], 0)
		self.assertEqual(self._level().on_hand, 6)

	def test_an_order_needs_a_name_goods_and_a_date_to_come(self):
		self._bill()
		self._refused("Select a customer", self._order, customer="   ")
		self._refused("Add at least one item", orders.create_order, "ORDT Nobody", [])
		self._refused("greater than zero", self._order, qty=0)
		self._refused("whole number", self._order, qty=1.5)
		self._refused("in the past", self._order, promised_on=add_days(today(), -1))

	def test_the_same_supplier_bill_is_not_entered_twice(self):
		self._bill(bill_no="ORDT-1")
		self._refused("already been entered", self._bill, bill_no="ORDT-1")
		self._refused("bill number", self._bill, bill_no="  ")
		self.assertEqual(self._level().on_hand, 10)

	def test_a_bill_brings_its_new_supplier_and_new_items_with_it(self):
		"""The way a real one arrives: another state, 5 percent, short HSN codes."""
		away = "08" if self.gstin[:2] != "08" else "09"
		pot, deer = f"ORDT Pot S/2 {self.tag}", f"ORDT Deer {self.tag}"
		rows = [
			{"goods_item": deer, "qty": 26, "unit_cost": 875},
			{"goods_item": f"  {pot} ", "qty": 11, "unit_cost": 650},
		]
		args = (f"ORDT Far {self.tag}", rows, "FY26-27/149", add_days(today(), -10), _gstin(away))
		shared = {"gst_rate": 5, "gst_hsn_code": "7326", "unit": "Set"}
		with change_settings("GST Settings", {"validate_hsn_code": 1, "min_hsn_digits": "4"}):
			frappe.clear_document_cache("GST Settings", "GST Settings")
			self.addCleanup(frappe.clear_document_cache, "GST Settings", "GST Settings")
			self._refused("HSN/SAC code", purchases.add_bill, *args)
			self.assertFalse(frappe.db.exists("Supplier", args[0]), "a refused bill leaves no supplier")
			bill = purchases.add_bill(*args, shared)
			self.assertEqual(goods.set_price(pot, 1100)["sell_price"], 1100)
			self._refused("greater than zero", goods.set_price, pot, 0)
		self.assertEqual((bill["goods_cost"], bill["gst"], bill["total"]), (29900, 1495, 31395))
		saved = frappe.get_doc("Purchase Invoice", bill["bill"])
		self.assertEqual(str(saved.bill_date), add_days(today(), -10))
		self.assertEqual([t.account_head.split(" ")[2] for t in saved.taxes if t.tax_amount], ["IGST"])
		self.assertEqual(goods.levels([pot])[pot].on_hand, 11)
		self._refused("already been entered", purchases.add_bill, *args, shared)

	def test_a_supplier_bill_needs_a_name_a_right_gst_number_and_a_past_date(self):
		row = [{"goods_item": self.backdrop, "qty": 1, "unit_cost": 1}]
		self._refused("Select a supplier", purchases.add_bill, " ", row, "1")
		self._refused("Invalid GSTIN", purchases.add_bill, "ORDT New", row, "1", None, "08ABC")
		self._refused("in the future", purchases.add_bill, "ORDT New", row, "1", add_days(today(), 1))

	def test_two_bills_at_different_costs_are_averaged(self):
		self._bill(qty=10, cost=2000)
		self._bill(qty=10, cost=2400)
		order = self._order(qty=5)
		self.assertEqual(orders.deliver(order["name"], 0)["earned"]["goods_cost"], 11000)

	# ---- who may see and do what ----------------------------------------- #
	def test_staff_take_and_deliver_orders_but_never_see_cost(self):
		self._bill()
		frappe.set_user(STAFF_USER)
		order = self._order(advance=1000)
		done = orders.deliver(order["name"], 0)
		self.assertIsNone(done["earned"])
		listed = goods.list_goods()
		self.assertNotIn("stock_value", listed)
		self.assertNotIn("owed_to_suppliers", listed)
		self.assertFalse([g for g in listed["goods"] if "value" in g or "average_cost" in g])
		for call in (
			lambda: self._bill(),
			lambda: orders.add_cost(order["name"], 100),
			lambda: purchases.list_suppliers(),
			lambda: self._goods("Staff made", 100),
			lambda: goods.set_price(self.backdrop, 1),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
