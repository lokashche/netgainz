# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Sales, Purchases and Accountant logins of a business that buys and sells goods.

Pinned:

* each can finish its own job, signed in as itself;
* whoever sells never receives what an item cost, or what a sale earned;
* money going out, corrections and cancellations stay with the owner;
* the accountant sees all of it and changes none of it;
* a request for anything but the app's own actions is refused, so the framework's API
  is not a way round the above;
* the owner gives out these roles, and can set a forgotten password.
"""

import base64
import importlib
import inspect
import io

import frappe
from frappe.utils import flt, set_request

from netgainz.net_gainz import permissions, staff_access
from netgainz.net_gainz.operations import bills, goods, opening, orders, parties, payments, purchases, returns
from netgainz.net_gainz.operations.test_orders import OWNER_USER, STAFF_USER, OrderCase

SALES_USER = "roles-sales@example.com"
BUYER_USER = "roles-purchases@example.com"
BOOKS_USER = "roles-accountant@example.com"
NOBODY = "roles-nobody@example.com"
PASSWORD = "Props!Counter#2026-Strong"
COST_KEYS = {"value", "average_cost", "stock_value", "owed_to_suppliers", "earned", "goods_cost", "pay"}


def _actions():
	"""Every method a goods role may call by its address, as (function, writes)."""
	for path in permissions._STAFF_METHODS:
		module = importlib.import_module(path.removeprefix("/api/method/").rstrip("."))
		for fn in vars(module).values():
			if fn in frappe.whitelisted and fn.__module__ == module.__name__:
				yield fn, "GET" not in frappe.allowed_http_methods_for_whitelisted_func[fn]


def _call_blank(fn):
	"""Call with nothing filled in: the role must be what refuses it."""
	needed = {
		p.name: "customer" if p.name == "kind" else None
		for p in inspect.signature(fn).parameters.values()
		if p.default is p.empty and p.kind is p.POSITIONAL_OR_KEYWORD
	}
	return fn(**needed)


def _filled(found, keys):
	"""Which of ``keys`` carry anything, anywhere inside an answer."""
	if isinstance(found, dict):
		here = {k for k, v in found.items() if k in keys and v is not None}
		return here.union(*(_filled(v, keys) for v in found.values()))
	if isinstance(found, list | tuple):
		return set().union(*(_filled(v, keys) for v in found))
	return set()


class TestGoodsRoles(OrderCase):
	def setUp(self):
		super().setUp()
		permissions.apply_permission_matrix()
		self._user(SALES_USER, permissions.SALES)
		self._user(BUYER_USER, permissions.PURCHASES)
		self._user(BOOKS_USER, permissions.ACCOUNTANT)
		self._user(NOBODY, "Blogger")
		self._buy("Administrator")

	def _buy(self, user, qty=10):
		frappe.set_user(user)
		return purchases.add_bill(
			frappe.db.get_value("Supplier", self.supplier, "supplier_name"),
			[{"goods_item": self.backdrop, "qty": qty, "unit_cost": 2000}],
			bill_no=f"R-{frappe.generate_hash(length=6)}",
		)

	def _sell(self, paid=0):
		return bills.create_bill(
			f"Roles Planner {self.tag}", [{"goods_item": self.backdrop, "qty": 2, "rate": 3000}], paid=paid
		)

	def _refused(self, fn, *args, **kw):
		with self.assertRaises(frappe.PermissionError):
			fn(*args, **kw)

	# ---- each does its own job --------------------------------------------- #
	def test_sales_sells_and_collects(self):
		frappe.set_user(SALES_USER)
		bill = self._sell(paid=1000)
		self.assertTrue(bill["bill_no"])
		bill = bills.collect(bill["name"], 500)
		parties.collect(bill["customer"], 500)
		self.assertEqual(orders.get_order(bill["name"])["paid"], 2000)
		order = orders.create_order(
			f"Roles Later {self.tag}", [{"goods_item": self.backdrop, "qty": 1, "rate": 3000}], advance=500
		)
		self.assertEqual(orders.deliver(order["name"])["status"], "Delivered")
		self.assertIn(bill["bill_no"], bills.bill_html(bill["name"]))
		saved = parties.save_party("customer", f"Roles New {self.tag}", phone="9876543210")
		self.assertTrue(parties.customer(saved["name"]))

	def test_sales_never_receives_cost_or_profit(self):
		frappe.set_user(SALES_USER)
		bill = self._sell(paid=1000)
		for answer in (
			bill,
			orders.get_order(bill["name"]),
			orders.list_orders(),
			goods.list_goods(),
			bills.overview(),
			bills.bill_options(),
			parties.home(),
			parties.customers(),
			parties.customer(bill["customer"]),
		):
			self.assertEqual(_filled(answer, COST_KEYS), set())

	def test_sales_is_refused_what_is_the_owners_or_the_buyers(self):
		frappe.set_user(SALES_USER)
		bill = self._sell(paid=1000)
		self._refused(returns.take_back, bill["name"])
		self._refused(returns.give_back, bill["customer"])
		self._refused(bills.correct_bill, bill["name"], [], "wrong")
		self._refused(payments.reverse, bill["payments"][0]["name"], "wrong")
		self._refused(orders.add_cost, bill["name"], 100)
		self._refused(goods.set_price, self.backdrop, 1)
		self._refused(goods.set_count, self.backdrop, 1)
		self._refused(purchases.overview)
		self._refused(purchases.list_suppliers)
		self._refused(parties.save_party, "supplier", "Roles Sneaky")
		self._refused(staff_access.get_staff)

	def test_purchases_enters_a_bill_with_a_new_item_and_its_photo(self):
		from PIL import Image

		picture = io.BytesIO()
		Image.new("RGB", (20, 20), "red").save(picture, "PNG")
		name = f"Roles Lantern {self.tag}"
		frappe.set_user(BUYER_USER)
		saved = parties.save_party("supplier", f"Roles Supplier {self.tag}", phone="9876543210")
		bill = purchases.add_bill(
			saved["supplier_name"],
			[
				{
					"goods_item": name,
					"qty": 3,
					"unit_cost": 400,
					"sell_price": 700,
					"photo": "data:image/png;base64," + base64.b64encode(picture.getvalue()).decode(),
				}
			],
			bill_no="RL-1",
			new_items={"gst_rate": 18, "gst_hsn_code": self._hsn(), "unit": "Nos"},
		)
		row = next(g for g in goods.list_goods()["goods"] if g["name"] == name)
		self.assertEqual((row["on_hand"], row["average_cost"]), (3, 400))
		self.assertTrue(row["photo"])
		self.assertEqual(purchases.get_bill(bill["bill"])["total"], bill["total"])
		self.assertTrue(purchases.supplier(saved["name"])["bills"])
		self.assertTrue(purchases.overview()["bills"])

	def _hsn(self):
		return frappe.db.get_value("Goods Item", self.backdrop, "gst_hsn_code")

	def test_purchases_is_refused_sales_and_money(self):
		bill = self._buy(BUYER_USER)
		self._refused(purchases.pay, self.supplier, 100)
		self._refused(purchases.cancel_bill, bill["bill"], "wrong")
		self._refused(goods.set_count, self.backdrop, 1)
		self._refused(goods.set_price, self.backdrop, 1)
		self._refused(self._sell)
		self._refused(parties.home)
		self._refused(parties.customers)
		self._refused(bills.overview)
		self._refused(orders.list_orders)
		self._refused(opening.get, "x")
		self.assertEqual(bills.bill_options()["customers"], [])
		self.assertNotIn("stock_value", goods.list_goods())

	def test_the_accountant_sees_everything(self):
		frappe.set_user(SALES_USER)
		bill = self._sell(paid=1000)
		frappe.set_user(BOOKS_USER)
		seen = orders.get_order(bill["name"])
		self.assertEqual(flt(seen["earned"]["goods_cost"]), 4000)
		self.assertFalse(seen["is_owner"])
		self.assertIn("stock_value", goods.list_goods())
		self.assertIsNotNone(parties.home()["pay"])
		self.assertTrue(purchases.overview()["bills"])
		self.assertTrue(parties.customers()["customers"])
		self.assertTrue(frappe.has_permission("Expense", "read"))
		self.assertFalse(frappe.has_permission("Expense", "write"))
		self.assertFalse(frappe.has_permission("Expense", "create"))

	# ---- nothing is left open ---------------------------------------------- #
	def test_the_accountant_can_change_nothing(self):
		writes = [fn for fn, writes in _actions() if writes]
		self.assertGreater(len(writes), 15)
		frappe.set_user(BOOKS_USER)
		for fn in writes:
			with self.subTest(fn=f"{fn.__module__}.{fn.__name__}"):
				self._refused(_call_blank, fn)

	def test_every_action_asks_for_a_role(self):
		frappe.set_user(NOBODY)
		for fn, _writes in _actions():
			with self.subTest(fn=f"{fn.__module__}.{fn.__name__}"):
				self._refused(_call_blank, fn)

	def test_these_roles_read_no_document_of_the_engine(self):
		for user in (SALES_USER, BUYER_USER, BOOKS_USER):
			frappe.set_user(user)
			for doctype in (
				"Sales Invoice",
				"Purchase Invoice",
				"Payment Entry",
				"Item",
				"Item Price",
				"Bin",
				"Stock Ledger Entry",
				"GL Entry",
				"Customer",
				"Supplier",
				"Goods Item",
				"Customer Order",
			):
				with self.subTest(user=user, doctype=doctype):
					self.assertFalse(frappe.has_permission(doctype, "read"))

	# ---- the way round, closed --------------------------------------------- #
	def _asks(self, user, path, method="GET", **form):
		frappe.set_user(user)
		set_request(method=method, path=path)
		self.addCleanup(setattr, frappe.local, "request", None)
		was, frappe.local.form_dict = frappe.local.form_dict, frappe._dict(form)
		try:
			permissions.confine_staff()
			return True
		except frappe.PermissionError:
			return False
		finally:
			frappe.local.form_dict = was

	def test_the_frameworks_own_api_is_closed_to_them(self):
		ours = "/api/method/netgainz.net_gainz.operations.goods.list_goods"
		for user in (SALES_USER, BUYER_USER, BOOKS_USER):
			with self.subTest(user=user):
				self.assertTrue(self._asks(user, ours))
				self.assertTrue(self._asks(user, "/api/method/logout", "POST"))
				self.assertTrue(self._asks(user, "/api/resource/Business Settings/Business Settings"))
				self.assertFalse(self._asks(user, "/api/resource/Business Settings/Business Settings", "PUT"))
				self.assertFalse(self._asks(user, ours, cmd="frappe.client.get_list"))
				for path in (
					"/",
					"/app",
					"/api/method/frappe.client.get_list",
					"/api/method/erpnext.stock.utils.get_incoming_rate",
					"/api/v2/method/frappe.client.get_list",
					"/api/resource/Item",
					"/api/resource/Sales Invoice/X",
					"/api/method/netgainz.net_gainz.accounting.offers.available_offers",
					"/private/files/x.pdf",
				):
					self.assertFalse(self._asks(user, path), path)

	def test_only_the_accountant_reads_expenses(self):
		for path in (
			"/api/resource/Expense",
			"/api/resource/Expense/EXP-1",
			"/api/resource/Expense Category",
		):
			self.assertTrue(self._asks(BOOKS_USER, path))
			self.assertFalse(self._asks(BOOKS_USER, path, "POST"))
			self.assertFalse(self._asks(BOOKS_USER, path, run_method="submit"))
			self.assertFalse(self._asks(SALES_USER, path))
		count = "/api/method/frappe.client.get_count"
		self.assertTrue(self._asks(BOOKS_USER, count, doctype="Expense"))
		self.assertFalse(self._asks(BOOKS_USER, count, doctype="Item"))

	def test_nobody_else_is_confined(self):
		for user in (OWNER_USER, STAFF_USER, "Administrator", "Guest"):
			self.assertTrue(self._asks(user, "/api/resource/Item"), user)

	# ---- giving the roles out ---------------------------------------------- #
	def _props(self):
		was = frappe.db.get_single_value("Business Settings", "vertical")
		frappe.db.set_single_value("Business Settings", "vertical", "Event Props")
		self.addCleanup(frappe.db.set_single_value, "Business Settings", "vertical", was)

	def test_the_owner_adds_each_role(self):
		self._props()
		for role, word in (
			(permissions.SALES, "sales"),
			(permissions.PURCHASES, "purchases"),
			(permissions.ACCOUNTANT, "accountant"),
		):
			frappe.set_user(OWNER_USER)
			email = f"roles-{word}-{self.tag}@example.com"
			staff_access.create_staff(email, f"Roles {word}", PASSWORD, role)
			row = next(r for r in staff_access.get_staff() if r["user"] == email)
			self.assertEqual(row["role"], role)
			self.assertEqual(frappe.db.get_value("User", email, "user_type"), "Website User")
			frappe.set_user(email)
			self.assertEqual(permissions.get_my_capabilities()["role"], word)
		frappe.set_user(OWNER_USER)
		with self.assertRaises(frappe.ValidationError):
			staff_access.create_staff(
				f"roles-desk-{self.tag}@example.com", "D", PASSWORD, permissions.GYM_STAFF
			)

	def test_a_gym_is_not_offered_them(self):
		was = frappe.db.get_single_value("Business Settings", "vertical")
		frappe.db.set_single_value("Business Settings", "vertical", "Gym")
		self.addCleanup(frappe.db.set_single_value, "Business Settings", "vertical", was)
		frappe.set_user(OWNER_USER)
		with self.assertRaises(frappe.ValidationError):
			staff_access.create_staff(f"roles-gym-{self.tag}@example.com", "G", PASSWORD, permissions.SALES)

	def test_the_staff_screen_is_told_the_same_list(self):
		"""One list decides both what the screen offers and what the server accepts."""
		kinds = frappe.get_meta("Business Settings").get_field("vertical").options.split("\n")
		self.assertLessEqual(set(permissions.LOGINS_BY_VERTICAL), set(kinds))
		was = frappe.db.get_single_value("Business Settings", "vertical")
		self.addCleanup(frappe.db.set_single_value, "Business Settings", "vertical", was)
		for kind in kinds:
			frappe.db.set_single_value("Business Settings", "vertical", kind)
			frappe.set_user(OWNER_USER)
			told = permissions.get_my_capabilities()["logins_offered"]
			self.assertEqual(told, list(permissions.logins_offered()))
			self.assertIn(permissions.GYM_OWNER, told)
			self.assertEqual(permissions.GYM_STAFF in told, kind != "Event Props")
			frappe.set_user(SALES_USER)
			self.assertEqual(permissions.get_my_capabilities()["logins_offered"], [])

	def test_the_owner_sets_a_forgotten_password(self):
		from frappe.utils.password import check_password

		self._props()
		frappe.set_user(OWNER_USER)
		email = f"roles-forgot-{self.tag}@example.com"
		staff_access.create_staff(email, "Forgot", PASSWORD, permissions.SALES)
		staff_access.set_staff_password(email, PASSWORD + "-2")
		self.assertEqual(check_password(email, PASSWORD + "-2"), email)
		with self.assertRaises(frappe.AuthenticationError):
			check_password(email, PASSWORD)
		frappe.set_user(SALES_USER)
		self._refused(staff_access.set_staff_password, email, PASSWORD)

	def test_an_owners_password_is_not_set_by_another_owner(self):
		self._user("roles-coowner@example.com", permissions.GYM_OWNER)
		frappe.set_user(OWNER_USER)
		self._refused(staff_access.set_staff_password, "roles-coowner@example.com", PASSWORD)
