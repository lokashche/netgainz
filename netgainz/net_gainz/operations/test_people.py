# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""One list of customers and suppliers for a gym, a turf and a shop.

Pinned: a saved customer is billed as themselves, a name only typed stays on the shared
walk-in; a member is on the list once and collecting from them brings their membership up
to date; a cancelled booking is not a sale; other branches' members stay out of sight.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.accounting import branch
from netgainz.net_gainz.operations import bookings, packs, parties, purchases, shop
from netgainz.net_gainz.operations.test_orders import _gstin
from netgainz.net_gainz.profit_first import accounts as pf_accounts

MANAGER = "ppl-manager@example.com"


class TestPeople(FrappeTestCase):
	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		branch.ensure_default_branch(pf_accounts.default_company())
		self.tag = frappe.generate_hash(length=6)
		self.who = f"PPL Arun {self.tag}"
		self.saved = parties.save_party("customer", self.who, phone="9000000001")["name"]
		self.turf = frappe.get_doc(
			{"doctype": "Facility", "facility_name": f"PPL Turf {self.tag}", "rate_per_hour": 1000}
		).insert(ignore_permissions=True)

	def _book(self, name="", start="07:00", **kw):
		return bookings.create_booking(self.turf.name, add_days(today(), 9), start, 60, name, **kw)

	def _billed_to(self, invoice):
		return frappe.db.get_value("Sales Invoice", invoice, "customer")

	def _row(self, name):
		return next((c for c in parties.customers()["customers"] if c["name"] == name), None)

	def _refused(self, words, fn, *args, **kw):
		with self.assertRaises(frappe.ValidationError) as caught:
			fn(*args, **kw)
		self.assertIn(words, str(caught.exception))

	def test_a_booking_goes_on_the_saved_customers_account(self):
		first, second = self._book(customer=self.saved), self._book(customer=self.saved, start="09:00")
		self.assertEqual(self._billed_to(first["sales_invoice"]), self.saved)
		self.assertEqual(frappe.db.get_value("Facility Booking", first["booking"], "customer_name"), self.who)
		total = first["grand_total"] + second["grand_total"]
		page = parties.customer(self.saved)
		self.assertEqual((page["owed"], len(page["bills"])), (total, 2))
		self.assertEqual({b["name"] for b in page["bills"]}, {first["booking"], second["booking"]})
		self.assertIn(self.turf.facility_name, page["bills"][0]["what"])
		self.assertEqual(page["bills"][0]["href"], f"/bookings?date={add_days(today(), 9)}")

		parties.collect(self.saved, first["grand_total"] + 100, "UPI")
		self.assertEqual(bookings.get_booking(first["booking"])["balance"], 0)
		self.assertEqual(bookings.get_booking(second["booking"])["paid"], 100)
		self.assertEqual(self._row(self.saved)["owed"], flt(total - first["grand_total"] - 100, 2))

	def test_a_name_only_typed_stays_a_walk_in(self):
		booked = self._book(self.who)
		walk_in = self._billed_to(booked["sales_invoice"])
		self.assertNotEqual(walk_in, self.saved, "typing a name does not guess who it is")
		self.assertTrue(parties.customer(walk_in)["walk_in"])
		self._refused("Collect on the booking", parties.collect, walk_in, 100)
		self._refused("Walk-in is for", parties.save_party, "customer", "Someone", name=walk_in)
		self.assertNotIn(walk_in, [p["name"] for p in parties.people()])

	def test_a_cancelled_booking_is_not_a_sale(self):
		booked = self._book(customer=self.saved)
		bookings.cancel_booking(booked["booking"])
		page = parties.customer(self.saved)
		self.assertEqual((page["owed"], page["billed"], page["bills"]), (0, 0, []))

	def test_a_shop_sale_and_a_day_pass_go_on_their_account(self):
		water = shop.save_product(f"PPL Water {self.tag}", 20)["name"]
		sold = shop.sell([{"product": water, "qty": 2}], customer=self.saved)
		guest = packs.sell_day_pass("", 150, customer=self.saved)
		self.assertEqual(guest["guest_name"], self.who)
		for bill in (sold, guest):
			self.assertEqual(self._billed_to(bill["sales_invoice"]), self.saved)
		page = parties.customer(self.saved)
		self.assertEqual({b["what"] for b in page["bills"]}, {"Shop", f"Day pass · {self.who}"})
		self.assertEqual(page["owed"], 0)
		self._refused("not in your list", packs.sell_day_pass, "", 150, customer="PPL nobody")

	def test_a_member_is_the_same_person_and_paying_updates_the_membership(self):
		ms = fx.enrol(f"PPL{self.tag}", amount=1000)
		member = frappe.get_doc("Member", ms.member)
		listed = [p for p in parties.people() if p["name"] == member.customer]
		self.assertEqual(
			[(p["customer_name"], p["member"]) for p in listed], [(member.full_name, member.name)]
		)
		booked = self._book(customer=member.customer)
		self.assertEqual(frappe.db.get_value("Facility Booking", booked["booking"], "member"), member.name)

		page = parties.customer(member.customer)
		dues = next(b for b in page["bills"] if b["href"] == f"/subscriptions/{ms.name}")
		self.assertEqual(dues["what"], ms.membership_plan)
		self.assertEqual(page["owed"], flt(dues["balance"] + booked["balance"], 2))
		parties.collect(member.customer, page["owed"])
		ms.reload()
		self.assertEqual(ms.status, "Paid")
		self.assertEqual(self._row(member.customer)["owed"], 0)
		self._refused(
			"on their member page", parties.save_party, "customer", "New Name", name=member.customer
		)

	def test_a_branch_manager_does_not_see_another_branchs_members(self):
		here = branch.create_branch(f"PPL Here {self.tag}")["name"]
		member = fx.make_member(f"PPL Elsewhere {self.tag}")
		if not frappe.db.exists("User", MANAGER):
			frappe.get_doc(
				{"doctype": "User", "email": MANAGER, "first_name": "m", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", MANAGER).add_roles(permissions.GYM_STAFF)
		frappe.db.delete("User Permission", {"user": MANAGER})
		frappe.get_doc(
			{"doctype": "User Permission", "user": MANAGER, "allow": "Business Branch", "for_value": here}
		).insert(ignore_permissions=True)
		self._book(customer=self.saved)
		frappe.set_user(MANAGER)
		names = [p["name"] for p in parties.people()]
		self.assertIn(self.saved, names)
		self.assertNotIn(member.customer, names)
		self.assertEqual(self._row(self.saved)["owed"], 0, "what they owe another branch is not shown")
		with self.assertRaises(frappe.PermissionError):
			parties.customer(member.customer)
		with self.assertRaises(frappe.PermissionError):
			packs.sell_day_pass("", 100, customer=member.customer, branch_name=here)

	def test_a_registered_customer_can_book_from_any_state(self):
		if not frappe.db.get_value("Company", pf_accounts.default_company(), "gstin"):
			self.skipTest("this company has no GST number")
		for i, (state, city, pin) in enumerate((("33", "Chennai", "600017"), ("29", "Bengaluru", "560001"))):
			firm = parties.save_party(
				"customer",
				f"PPL Firm {state} {self.tag}",
				gstin=_gstin(state),
				line="1 A",
				city=city,
				pincode=pin,
			)["name"]
			booked = self._book(customer=firm, start=f"{11 + i}:00")
			self.assertEqual(self._billed_to(booked["sales_invoice"]), firm)

	def test_a_supplier_shows_what_was_spent_with_them(self):
		name = f"PPL Traders {self.tag}"
		saved = parties.save_party("supplier", name)["name"]
		water = shop.save_product(f"PPL Soda {self.tag}", 20)["name"]
		shop.stock_in([{"product": water, "qty": 10, "unit_cost": 12}], supplier=name.upper())
		self.assertEqual([e["amount"] for e in purchases.supplier(saved)["expenses"]], [120])
		row = next(s for s in purchases.overview()["suppliers"] if s["name"] == saved)
		self.assertEqual((row["spent"], row["owed"]), (120, 0))
