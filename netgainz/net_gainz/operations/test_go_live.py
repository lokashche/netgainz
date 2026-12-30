# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""What a business needs in its first week: its address, what was owed before, an order
called off, and an invoice put right.

Pinned: a changed address leaves old invoices as they were; an opening balance is due and
can be paid but is never a sale; a cancelled order frees its items and its advance goes
back or is held, never lost; a corrected invoice carries its payments across, and every
credit note, invoice and balance adds up afterwards.
"""

import frappe
from frappe.utils import add_days, add_years, flt, today

from netgainz.net_gainz.operations import (
	bills,
	business,
	opening,
	orders,
	parties,
	payments,
	purchases,
	returns,
)
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER, OrderCase, _gstin


class GoLiveCase(OrderCase):
	def setUp(self):
		super().setUp()
		self._bill()
		self.buyer = f"GOLT Buyer {self.tag}"
		frappe.set_user(OWNER_USER)

	def _line(self, qty=4, rate=3000):
		return [{"goods_item": self.backdrop, "qty": qty, "rate": rate}]

	def _sell(self, qty=4, paid=0, mode="Cash", who=None, **kw):
		return bills.create_bill(who or self.buyer, self._line(qty), paid, mode, **kw)

	def _ledger(self, customer):
		"""What the accounts say this customer owes, whatever the invoices say."""
		return flt(
			frappe.db.sql(
				"""SELECT SUM(debit - credit) FROM `tabGL Entry`
				WHERE party_type = 'Customer' AND party = %s AND is_cancelled = 0""",
				customer,
			)[0][0],
			2,
		)


class TestAddress(GoLiveCase):
	def test_a_new_address_is_on_new_invoices_only(self):
		pin = business.details()["address"]["pincode"]
		before = self._sell(qty=1)
		where = {"line": f"7 New Road {self.tag}", "city": "Chennai", "pincode": pin}
		self.assertEqual(business.save_details(address=frappe.as_json(where))["address"], where)
		waiting = self._order(qty=1)
		where = {**where, "line": f"8 Newer Road {self.tag}"}
		business.save_details(address=where)
		self.assertNotIn("New", " ".join(bills._bill(before["name"])["seller"]["lines"]))
		self.assertIn("8 Newer", bills._bill(self._sell(qty=1)["name"])["seller"]["lines"][0])
		# An order taken before the move is invoiced from where the business is now.
		self.assertIn("8 Newer", bills._bill(orders.deliver(waiting["name"])["name"])["seller"]["lines"][0])
		count = frappe.db.count("Address", {"address_title": self.company})
		business.save_details(address=where)
		self.assertEqual(frappe.db.count("Address", {"address_title": self.company}), count)
		self.assertEqual(business.save_details()["address"], where)

	def test_a_half_or_wrong_address_is_refused(self):
		now = business.details()["address"]
		self._refused("address, city and PIN", business.save_details, address={"line": "1 Road"})
		self._refused("address, city and PIN", business.save_details, address={})
		self._refused("PIN code", business.save_details, address={**now, "pincode": "999999"})
		self.assertEqual(business.details()["address"], now)
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			business.save_details(address=now)

	def test_the_first_address_of_a_new_business(self):
		frappe.set_user("Administrator")
		pin = business.details()["address"]["pincode"]
		linked = frappe.get_all(
			"Dynamic Link", {"link_doctype": "Company", "parenttype": "Address"}, pluck="parent"
		)
		frappe.db.set_value("Address", {"name": ["in", linked]}, "disabled", 1)
		frappe.set_user(OWNER_USER)
		self.assertEqual(business.details()["address"]["line"], "")
		self._refused("Invoice settings", self._sell, 1)
		business.save_details(phone="9000000000")
		business.save_details(address={"line": "1 First Road", "city": "Chennai", "pincode": pin})
		self.assertEqual(self._sell(1)["total"], 3540)


class TestOpening(GoLiveCase):
	def _customer(self, **kw):
		return parties.save_party("customer", self.buyer, **kw)["name"]

	def test_a_customers_old_balance_is_due_and_no_sale(self):
		customer = self._customer()
		home, month = parties.home(), bills.overview()
		added = opening.add("customer", customer, 12500.50, add_days(today(), -40), "OLD/17")
		after, listed = parties.home(), bills.overview()
		self.assertAlmostEqual(after["collect"]["amount"] - home["collect"]["amount"], 12500.50)
		self.assertAlmostEqual(listed["to_collect"]["amount"] - month["to_collect"]["amount"], 12500.50)
		self.assertEqual((after["month"], after["today"]), (home["month"], home["today"]))
		self.assertEqual(listed["month"], month["month"])
		page = parties.customer(customer)
		self.assertEqual((page["owed"], page["billed"]), (12500.50, 0))
		row = page["bills"][0]
		self.assertEqual((row["what"], row["bill_no"]), ("Opening balance", "OLD/17"))
		self.assertEqual(row["href"], f"/opening/{added['name']}")
		listed = next(c for c in parties.customers()["customers"] if c["name"] == customer)
		self.assertEqual((listed["owed"], listed["bills"], listed["last"]), (12500.50, 0, None))
		self.assertEqual(listed["oldest_unpaid"], 40)
		income = frappe.get_all(
			"GL Entry", {"voucher_no": added["name"], "is_cancelled": 0}, ["account", "is_opening"]
		)
		kinds = {frappe.db.get_value("Account", g.account, "root_type") for g in income}
		self.assertNotIn("Income", kinds)
		self.assertEqual({g.is_opening for g in income}, {"Yes"})

	def test_it_is_received_oldest_first_and_reversed(self):
		customer = self._customer()
		name = opening.add("customer", customer, 1000, add_days(today(), -5))["name"]
		self._sell(qty=1)
		self.assertEqual(parties.collect(customer, 1500, "UPI", reference="U1")["owed"], 3040)
		page = opening.get(name)
		self.assertEqual((page["balance"], page["payments"][0]["reference"]), (0, "U1"))
		self._refused("Reverse the payment", opening.cancel, name, "Wrong")
		payments.reverse(page["payments"][0]["name"], "Wrong customer")
		self.assertEqual(opening.get(name)["balance"], 1000)
		self._refused("Enter the reason", opening.cancel, name)
		opening.cancel(name, "Already paid")
		page = opening.get(name)
		self.assertEqual(
			(page["cancelled"], page["balance"], page["cancel_reason"]), (True, 0, "Already paid")
		)
		self.assertEqual(parties.customer(customer)["owed"], 3040)
		self.assertEqual(self._ledger(customer), 3040)
		self._refused("already been cancelled", opening.cancel, name, "Again")

	def test_a_registered_customer_has_no_gst_on_it(self):
		pin = business.details()["address"]["pincode"]
		customer = self._customer(gstin=_gstin(self.gstin[:2]), line="2 Road", city="Chennai", pincode=pin)
		name = opening.add("customer", customer, 5900, today())["name"]
		self.assertEqual(opening.get(name)["total"], 5900)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", name, "total_taxes_and_charges")), 0)

	def test_gst_invoice_numbers_have_no_gap(self):
		customer = self._customer()
		first = self._sell(qty=1)["bill_no"]
		self.assertTrue(opening.add("customer", customer, 10)["name"].startswith("OPEN-"))
		second = self._sell(qty=1)["bill_no"]
		self.assertEqual(int(second.rsplit("-", 1)[-1]) - int(first.rsplit("-", 1)[-1]), 1)

	def test_a_suppliers_old_bill_is_paid_like_any_other(self):
		owed = purchases.owed()
		name = opening.add("supplier", self.supplier, 8000, add_days(today(), -60), "S-9")["name"]
		plain = opening.add("supplier", self.supplier, 50)["name"]
		self.assertAlmostEqual(purchases.owed() - owed, 8050)
		bill = purchases.get_bill(name)
		self.assertEqual((bill["opening"], bill["gst"], bill["bill_no"]), (True, 0, "S-9"))
		self.assertEqual(bill["date"], str(add_days(today(), -60)))
		purchases.pay(self.supplier, 8000, "UPI", bill=name)
		self.assertEqual(purchases.get_bill(name)["balance"], 0)
		purchases.cancel_bill(plain, "Wrong amount")
		self.assertAlmostEqual(purchases.owed() - owed, 0)
		self.assertEqual(self._level().on_hand, 10)

	def test_a_bill_older_than_the_accounts_keeps_its_own_date(self):
		old = add_years(today(), -12)
		customer = self._customer()
		name = opening.add("customer", customer, 700, old)["name"]
		self.assertEqual(opening.get(name)["date"], str(old))
		name = opening.add("supplier", self.supplier, 700, old, "ANCIENT")["name"]
		self.assertEqual(purchases.get_bill(name)["date"], str(old))

	def test_what_is_refused(self):
		customer = self._customer()
		opening.add("customer", customer, 100, number="A1")
		self._refused("already been entered", opening.add, "customer", customer, 100, number="A1")
		opening.add("supplier", self.supplier, 100, number="B1")
		self._refused("already been entered", opening.add, "supplier", self.supplier, 9, number="B1")
		self._refused("greater than zero", opening.add, "customer", customer, 0)
		self._refused("in the future", opening.add, "customer", customer, 5, add_days(today(), 1))
		self._refused("not found", opening.add, "customer", "nobody at all", 5)
		self._refused("customer or supplier", opening.add, "Company", self.company, 5)
		walk_in = self._sell(qty=1, paid=3540, who=orders.WALK_IN)["customer"]
		self._refused("walk-in", opening.add, "customer", walk_in, 5)
		self._refused("not found", opening.get, self._sell(qty=1)["bill_no"])
		frappe.set_user(STAFF_USER)
		for call in (
			lambda: opening.add("customer", customer, 5),
			lambda: opening.get("x"),
			lambda: opening.cancel("x", "y"),
		):
			with self.assertRaises(frappe.PermissionError):
				call()


class TestCancelOrder(GoLiveCase):
	def test_items_are_free_again_and_it_stays_listed(self):
		order = self._order()
		self.assertEqual(self._level().free, 6)
		self._refused("Enter the reason", orders.cancel_order, order["name"])
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			orders.cancel_order(order["name"], "x")
		frappe.set_user(OWNER_USER)
		after = orders.cancel_order(order["name"], "Event called off")
		self.assertEqual(
			(after["status"], after["cancelled"], after["balance"], after["cancel_reason"]),
			("Cancelled", True, 0, "Event called off"),
		)
		self.assertEqual((self._level().free, self._level().on_hand), (10, 10))
		self._refused("has been cancelled", orders.deliver, order["name"])
		self._refused("has been cancelled", orders.cancel_order, order["name"], "Again")
		row = next(o for o in orders.list_orders()["orders"] if o["name"] == order["name"])
		self.assertEqual((row["status"], row["balance"]), ("Cancelled", 0))
		self.assertEqual(parties.customer(order["customer"])["orders"], [])

	def test_a_delivered_order_is_not_cancelled_here(self):
		self._refused("already been delivered", orders.cancel_order, self._sell()["name"], "x")

	def test_the_advance_goes_back(self):
		received = parties.home()["today"]["received"]
		order = self._order(advance=5000)
		after = orders.cancel_order(order["name"], "Called off", "back", "UPI", "U77")
		self.assertEqual((after["advance_refunded"], after["advance_kept"], after["credit"]), (5000, 0, 0))
		self.assertAlmostEqual(parties.home()["today"]["received"], received)
		self.assertEqual(self._ledger(order["customer"]), 0)
		self.assertEqual(returns.credit_of(order["customer"]), 0)
		self.assertEqual(
			flt(frappe.db.get_value("Payment Entry", order["payments"][0]["name"], "unallocated_amount")), 0
		)
		# The receipt and its refund are settled against each other, neither left open.
		still_open = frappe.db.sql(
			"""SELECT against_voucher_no, SUM(amount) FROM `tabPayment Ledger Entry`
			WHERE party = %s AND delinked = 0 GROUP BY against_voucher_no HAVING ABS(SUM(amount)) > 0.005""",
			order["customer"],
		)
		self.assertEqual(still_open, ())
		self._refused("refunded", payments.reverse, order["payments"][0]["name"], "x")

	def test_a_reversed_advance_is_not_refunded(self):
		order = self._order(advance=5000)
		payments.reverse(order["payments"][0]["name"], "Wrong")
		self.assertEqual(orders.cancel_order(order["name"], "Off")["advance_refunded"], 0)

	def test_the_advance_is_kept_and_pays_the_next_invoices(self):
		order = self._order(advance=5000, customer=self.buyer)
		after = orders.cancel_order(order["name"], "Postponed", "keep")
		self.assertEqual((after["advance_kept"], returns.credit_of(order["customer"])), (5000, 5000))
		self.assertEqual(parties.customer(order["customer"])["credit"], 5000)
		held = {c.name: c.credit for c in bills.bill_options()["customers"]}
		self.assertEqual(held[order["customer"]], 5000)
		first = self._sell(qty=1, use_credit=1)
		self.assertEqual((first["balance"], first["credit"]), (0, 1460))
		self.assertEqual((first["payments"][0]["mode"], first["payments"][0]["amount"]), ("Cash", 3540))
		later = self._sell(qty=1)
		self.assertEqual(returns.use_credit(later["name"])["balance"], 2080)
		self.assertEqual(self._ledger(order["customer"]), 2080)
		self._refused("no credit balance", returns.use_credit, later["name"])

	def test_a_kept_advance_and_a_return_are_given_back_together(self):
		order = self._order(advance=5000, customer=self.buyer)
		orders.cancel_order(order["name"], "Postponed", "keep")
		sale = self._sell(qty=2, paid=7080)
		returns.take_back(sale["name"], [{"line": sale["items"][0]["line"], "qty": 1}], money="keep")
		self.assertEqual(returns.credit_of(sale["customer"]), 8540)
		self.assertEqual(returns.give_back(sale["customer"], "UPI", "R1")["given"], 8540)
		self.assertEqual(returns.credit_of(sale["customer"]), 0)
		self.assertEqual(self._ledger(sale["customer"]), 0)


class TestCorrect(GoLiveCase):
	def _fix(self, sale, qty=4, rate=2500, reason="Wrong price", **kw):
		return bills.correct_bill(sale["name"], self._line(qty, rate), reason, **kw)

	def test_a_wrong_price_on_an_unpaid_invoice(self):
		sale = self._sell()
		orders.add_cost(sale["name"], 900)
		new = self._fix(sale)
		self.assertEqual((new["total"], new["balance"], new["credit"]), (11800, 11800, 0))
		self.assertEqual(new["corrects"], {"name": sale["name"], "bill_no": sale["bill_no"]})
		self.assertEqual(new["earned"]["left"], 10000 - 8000 - 900)
		old = orders.get_order(sale["name"])
		self.assertTrue(old["cancelled"])
		self.assertEqual((old["balance"], old["corrected_by"]["bill_no"]), (0, new["bill_no"]))
		self.assertEqual(old["earned"]["left"], 0)
		self.assertEqual(self._level().on_hand, 6)
		self.assertEqual(self._ledger(sale["customer"]), 11800)
		self.assertIn(f"Replaces {sale['bill_no']}", bills.bill_html(new["name"]))
		self.assertIn(f"Replaced by invoice {new['bill_no']}", bills.bill_html(sale["name"]))
		self._refused("cannot be corrected", self._fix, sale)

	def test_what_was_paid_moves_across(self):
		received = parties.home()["today"]["received"]
		sale = self._sell(paid=5000)
		new = self._fix(sale)
		self.assertEqual((new["paid"], new["balance"], new["credit"]), (5000, 6800, 0))
		self.assertEqual(new["payments"][0]["mode"], f"Transferred from invoice {sale['bill_no']}")
		self.assertAlmostEqual(parties.home()["today"]["received"] - received, 5000)
		# And a second correction carries it again.
		again = self._fix(new, qty=3)
		self.assertEqual((again["paid"], again["balance"]), (5000, 3850))
		self.assertEqual(self._ledger(sale["customer"]), 3850)

	def test_paid_too_much_goes_back_or_is_kept(self):
		received = parties.home()["today"]["received"]
		new = self._fix(self._sell(paid=14160), payment_mode="UPI", reference="R2")
		self.assertEqual((new["paid"], new["balance"], new["credit"]), (11800, 0, 0))
		self.assertAlmostEqual(parties.home()["today"]["received"] - received, 11800)
		new = self._fix(new, qty=3, money="keep")
		self.assertEqual((new["paid"], new["balance"], new["credit"]), (8850, 0, 2950))
		self.assertEqual(self._ledger(new["customer"]), -2950)

	def test_the_rest_is_received_at_once(self):
		new = self._fix(self._sell(qty=1, paid=3540), qty=2, rate=3000, paid_in_full=1, payment_mode="UPI")
		self.assertEqual((new["paid"], new["balance"]), (7080, 0))
		self._refused("cannot be more than", self._fix, new, qty=3, rate=3000, paid=9999)
		self.assertFalse(orders.get_order(new["name"])["cancelled"])

	def test_other_credit_is_left_alone(self):
		sale = self._sell(qty=2, paid=7080)
		returns.take_back(sale["name"], [{"line": sale["items"][0]["line"], "qty": 1}], money="keep")
		new = self._fix(self._sell(qty=1), qty=1)
		self.assertEqual((new["balance"], new["credit"]), (2950, 3540))

	def test_all_the_stock_can_be_on_the_invoice(self):
		sale = self._sell(qty=10)
		self.assertEqual(self._fix(sale, qty=10)["total"], 29500)
		self.assertEqual(self._level().on_hand, 0)

	def test_a_wrong_customer(self):
		sale = self._sell()
		right = f"GOLT Right {self.tag}"
		new = self._fix(sale, rate=3000, reason="Wrong customer", customer_name=right)
		self.assertEqual((new["customer_name"], new["balance"]), (right, 14160))
		self.assertEqual((self._ledger(sale["customer"]), self._ledger(new["customer"])), (0, 14160))
		paid = self._sell(paid=1000)
		self._refused("reverse the payment first", self._fix, paid, customer_name=right)

	def test_a_walk_in_sale(self):
		sale = self._sell(paid=14160, who=orders.WALK_IN)
		new = self._fix(sale, money="keep")
		# Nobody to keep it for, so the difference is given back.
		self.assertEqual((new["balance"], new["credit"], new["paid"]), (0, 0, 11800))
		self._refused("paid in full", self._fix, new, qty=5)
		self.assertFalse(orders.get_order(new["name"])["cancelled"])

	def test_a_refusal_changes_nothing(self):
		sale = self._sell(paid=5000)
		self._refused("available", self._fix, sale, qty=11)
		self._refused("Enter the reason", self._fix, sale, reason=" ")
		now = orders.get_order(sale["name"])
		self.assertEqual((now["balance"], now["notes"], now["corrected_by"]), (9160, [], None))
		self.assertEqual(self._level().on_hand, 6)
		returns.take_back(sale["name"], [{"line": sale["items"][0]["line"], "qty": 1}])
		self._refused("cannot be corrected", self._fix, sale)
		self._refused("no invoice yet", self._fix, self._order(qty=1))
		frappe.set_user(STAFF_USER)
		with self.assertRaises(frappe.PermissionError):
			self._fix(sale)
