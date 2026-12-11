# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""The shop: drinks, snacks and supplements sold over a counter or out of a fridge.

Pinned:

* a product gets a NON-stock sellable Item with its tax code and the Item Tax
  Template for its GST rate, kept in step when the rate changes; a rate the business
  cannot bill is refused;
* stock on hand is the sum of the log, and a sale that takes it below zero still goes
  through — with a warning, never an error;
* a basket of differently-taxed products bills each line at its own rate with the GST
  inside the price, and the invoice total is the sum of the labels to the paisa;
* shop takings are real revenue (ex-GST) to Profit First and the dashboard, and never
  member revenue to commissions — a member's purchase on their own account included;
* stock coming in is ONE Pass-Through expense, and remembers each product's cost;
* a count turns missing stock into a sale for what was actually collected (the gap
  reported as short), a declared loss, or — with no money at all — a loss outright;
  a surplus is a correction; more money than the missing stock is worth is refused;
* the desk sells, counts and takes stock in, the products are the owner's, and a
  branch manager sees and sells only at their own branch.

Every figure is asserted on records this module made, as a before / after
difference: the site it runs on may hold other products, sales and money.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch
from netgainz.net_gainz.accounting import billing_fixtures as fx
from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates, item_tax_template
from netgainz.net_gainz.operations import packs, shop
from netgainz.net_gainz.profit_first import accounts as pf_accounts
from netgainz.net_gainz.profit_first import calc
from netgainz.net_gainz.profit_first import instant_assessment as ia

STAFF_USER = "sht-counter@example.com"
MANAGER_USER = "sht-kiosk-manager@example.com"
VISITOR_USER = "sht-visitor@example.com"


class TestShop(FrappeTestCase):
	def setUp(self):
		fx.ensure_cash_account()
		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		self.company = pf_accounts.default_company()
		self.home = branch.ensure_default_branch(self.company)
		self.rates = billable_tax_rates(self.company)
		for email, role in (
			(STAFF_USER, permissions.GYM_STAFF),
			(MANAGER_USER, permissions.GYM_STAFF),
			(VISITOR_USER, None),
		):
			self._user(email, role)
		frappe.db.delete("User Permission", {"user": MANAGER_USER})

	def tearDown(self):
		frappe.set_user("Administrator")

	# ---- helpers --------------------------------------------------------- #
	def _user(self, email, role):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": email.split("@")[0],
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		if role:
			user = frappe.get_doc("User", email)
			if role not in [r.role for r in user.roles]:
				user.append("roles", {"role": role})
				user.save(ignore_permissions=True)

	def _needs(self, *rates):
		missing = [rate for rate in rates if float(rate) not in self.rates]
		if missing:
			self.skipTest(
				f"this test company cannot bill GST at {missing} percent (it can bill {self.rates})"
			)

	def _product(self, label, price, cost=0.0, gst=0.0, **fields):
		return shop.save_product(
			f"SHT {label} {frappe.generate_hash(length=5)}", price, cost_price=cost, gst_rate=gst, **fields
		)["name"]

	def _kiosk(self):
		"""A branch of its own, so "today at this branch" holds only this test's sales."""
		return branch.create_branch(f"SHT Kiosk {frappe.generate_hash(length=5)}")["name"]

	def _shelf(self):
		"""A kiosk with 10 of A (sells at 20, costs 12) and 5 of B (sells at 50, costs 30)."""
		kiosk = self._kiosk()
		a = self._product("Water", 20.0)
		b = self._product("Shake", 50.0)
		shop.stock_in(
			[{"product": a, "qty": 10, "unit_cost": 12}, {"product": b, "qty": 5, "unit_cost": 30}],
			branch_name=kiosk,
		)
		return kiosk, a, b

	def _stock(self, product, at=None):
		return shop.stock_levels([at] if at else None).get(product, 0.0)

	def _log(self, product):
		return frappe.get_all(
			"Shop Stock Entry",
			filters={"product": product},
			fields=["name", "qty", "kind", "unit_cost", "branch"],
			order_by="creation asc, name asc",
		)

	def _invoice(self, name):
		return frappe.get_doc("Sales Invoice", name)

	def _cash(self):
		return billing.gym_collected_paise(today(), today())

	def _pass_through(self):
		month = getdate(today())
		buckets, _ = ia._expense_buckets_paise(get_first_day(month), get_last_day(month), True)
		return buckets[calc.PASS_THROUGH]

	# ---- products --------------------------------------------------------- #
	def test_a_product_gets_a_non_stock_item_that_bills_its_own_rate(self):
		self._needs(5, 18)
		name = self._product("Energy Drink", 125.0, cost=80.0, gst=18, low_stock_at=3)
		product = frappe.get_doc("Shop Product", name)
		self.assertTrue(product.gst_hsn_code, "the tax code is defaulted, so it can always be sold")

		item = frappe.get_doc("Item", product.item)
		self.assertEqual((item.is_stock_item, item.is_sales_item), (0, 1), "no warehouse, no valuation")
		self.assertEqual(item.gst_hsn_code, product.gst_hsn_code)
		self.assertEqual([row.item_tax_template for row in item.taxes], [item_tax_template(18, self.company)])

		row = shop.save_product(sell_price=130, cost_price=80, gst_rate=5, low_stock_at=3, name=name)
		self.assertEqual(
			set(row),
			{
				"name",
				"product_name",
				"is_active",
				"sell_price",
				"cost_price",
				"gst_rate",
				"gst_hsn_code",
				"low_stock_at",
				"stock",
				"low",
			},
		)
		self.assertEqual(
			(row["sell_price"], row["gst_rate"], row["stock"], row["low"]), (130.0, 5.0, 0.0, True)
		)
		item.reload()
		self.assertEqual(
			[r.item_tax_template for r in item.taxes],
			[item_tax_template(5, self.company)],
			"the rate changed, so the next sale bills the new one",
		)
		self.assertEqual(shop.list_products()["tax_rates"], self.rates)

	def test_a_product_needs_a_price_and_a_rate_the_business_can_bill(self):
		with self.assertRaises(frappe.ValidationError):
			self._product("Free", 0)
		with self.assertRaises(frappe.ValidationError):
			self._product("Odd Rate", 20, gst=7.3)
		with self.assertRaises(frappe.ValidationError):
			self._product("Negative Cost", 20, cost=-1)

	# ---- stock is a log ---------------------------------------------------- #
	def test_stock_is_the_logs_sum_and_selling_below_zero_only_warns(self):
		water = self._product("Water", 20.0, low_stock_at=2)
		self.assertEqual(self._stock(water), 0.0)

		shop.stock_in([{"product": water, "qty": 10, "unit_cost": 12}])
		first = shop.sell([{"product": water, "qty": 4}])
		self.assertEqual((first["units"], first["total"], first["warnings"]), (4.0, 80.0, []))
		self.assertEqual(self._stock(water), 6.0)

		second = shop.sell(frappe.as_json([{"product": water, "qty": 8}]))
		self.assertEqual(second["total"], 160.0, "the sale went through")
		self.assertEqual(self._stock(water), -2.0)
		self.assertEqual(len(second["warnings"]), 1)
		self.assertIn(frappe.db.get_value("Shop Product", water, "product_name"), second["warnings"][0])

		log = self._log(water)
		self.assertEqual(
			[(row.kind, row.qty) for row in log], [("Stock In", 10.0), ("Sale", -4.0), ("Sale", -8.0)]
		)
		self.assertEqual([row.unit_cost for row in log], [12.0, 12.0, 12.0], "each sale remembers its cost")
		listed = next(p for p in shop.list_products()["products"] if p["name"] == water)
		self.assertEqual((listed["stock"], listed["low"]), (-2.0, True))

		# The log is added to, never rewritten.
		line = frappe.get_doc("Shop Stock Entry", log[0].name)
		line.qty = 100
		with self.assertRaises(frappe.ValidationError):
			line.save(ignore_permissions=True)

	def test_a_sale_needs_real_products_and_whole_units(self):
		water = self._product("Water", 20.0)
		retired = self._product("Retired", 20.0, is_active=0)
		for items in (
			[],
			[{"product": "SHT No Such Product", "qty": 1}],
			[{"product": water, "qty": 0}],
			[{"product": water, "qty": 1.5}],
			[{"product": water, "qty": 1, "rate": 0}],
			[{"product": retired, "qty": 1}],
		):
			with self.assertRaises(frappe.ValidationError, msg=str(items)):
				shop.sell(items)
		with self.assertRaises(frappe.ValidationError):
			shop.sell([{"product": water, "qty": 1}], payment_mode="Barter")
		self.assertEqual(self._log(water), [], "a refused sale leaves no trace")
		self.assertEqual(frappe.db.count("Shop Sale Item", {"product": water}), 0)

	# ---- the money --------------------------------------------------------- #
	def test_a_mixed_basket_bills_each_line_at_its_own_rate_with_gst_inside(self):
		self._needs(0, 5, 18)
		water = self._product("Water", 20.0, gst=5)
		drink = self._product("Energy Drink", 125.0, gst=18)
		banana = self._product("Banana", 10.0, gst=0)
		cash, members = self._cash(), billing.membership_collected_paise(today(), today())

		sale = shop.sell(
			[
				{"product": water, "qty": 3},
				{"product": drink, "qty": 2},
				{"product": banana, "qty": 1},
			],
			payment_mode="UPI",
		)

		self.assertEqual(sale["total"], 320.0, "3 x 20 + 2 x 125 + 10: the sum of the labels")
		self.assertEqual(sale["units"], 6.0)
		si = self._invoice(sale["sales_invoice"])
		self.assertEqual((si.docstatus, flt(si.grand_total), flt(si.outstanding_amount)), (1, 320.0, 0.0))
		self.assertTrue(si.taxes and all(tax.included_in_print_rate for tax in si.taxes))
		self.assertEqual(
			frappe.db.get_value("Customer", si.customer, "customer_name"), packs.WALKIN_CUSTOMER_NAME
		)

		lines = {row.item_code: row for row in si.items}
		for product, rate, gross in ((water, 5, 60.0), (drink, 18, 250.0), (banana, 0, 10.0)):
			row = lines[frappe.db.get_value("Shop Product", product, "item")]
			self.assertEqual(row.item_tax_template, item_tax_template(rate, self.company))
			self.assertEqual(flt(row.amount), gross, "the line shows the label price")
			self.assertAlmostEqual(flt(row.net_amount), gross / (1 + rate / 100), delta=0.02)
		net = 60 / 1.05 + 250 / 1.18 + 10
		self.assertAlmostEqual(flt(si.net_total), net, delta=0.03)
		self.assertAlmostEqual(flt(si.total_taxes_and_charges), 320.0 - net, delta=0.03)

		pe = frappe.get_doc("Payment Entry", sale["payment_entry"])
		self.assertEqual((pe.docstatus, pe.mode_of_payment, flt(pe.paid_amount)), (1, "UPI", 320.0))
		# Real revenue, before GST — and nothing a coach is paid commission on.
		self.assertAlmostEqual(self._cash() - cash, calc.to_paise(si.net_total), delta=1)
		self.assertEqual(billing.membership_collected_paise(today(), today()), members)

	def test_the_price_on_the_day_can_differ_from_the_label(self):
		water = self._product("Water", 20.0)
		sale = shop.sell([{"product": water, "qty": 2, "rate": 15}, {"product": water, "qty": 1}])
		self.assertEqual(sale["total"], 50.0, "two at 15 and one at the label price")
		record = frappe.get_doc("Shop Sale", sale["sale"])
		self.assertEqual(
			sorted((row.qty, row.rate, row.amount) for row in record.items),
			[(1.0, 20.0, 20.0), (2.0, 15.0, 30.0)],
		)
		self.assertEqual((record.kind, record.payment_mode, flt(record.total)), ("Counter", "Cash", 50.0))

	def test_a_members_purchase_goes_on_their_own_account_and_branch(self):
		kiosk = self._kiosk()
		shake = self._product("Shake", 150.0)
		member = frappe.get_doc(
			{
				"doctype": "Member",
				"full_name": f"SHT Member {frappe.generate_hash(length=5)}",
				"branch": kiosk,
			}
		).insert(ignore_permissions=True)
		cash, members = self._cash(), billing.membership_collected_paise(today(), today())

		sale = shop.sell([{"product": shake, "qty": 2}], member=member.name)

		si = self._invoice(sale["sales_invoice"])
		self.assertEqual(si.customer, frappe.db.get_value("Member", member.name, "customer"))
		self.assertEqual(si.cost_center, branch.branch_cost_center(kiosk, self.company))
		record = frappe.get_doc("Shop Sale", sale["sale"])
		self.assertEqual(
			(record.member, record.member_name, record.branch), (member.name, member.full_name, kiosk)
		)
		self.assertEqual(self._stock(shake, kiosk), -2.0, "sold at the member's branch")

		self.assertAlmostEqual(self._cash() - cash, calc.to_paise(si.net_total), delta=1)
		self.assertGreater(self._cash(), cash)
		self.assertEqual(
			billing.membership_collected_paise(today(), today()),
			members,
			"a shake on a member's account is still not membership revenue",
		)
		today_rows = shop.shop_today(branch=kiosk)["sales"]
		self.assertEqual(
			[(r["name"], r["member_name"]) for r in today_rows], [(sale["sale"], member.full_name)]
		)

		# A branch named outright wins over the member's own.
		elsewhere = shop.sell([{"product": shake, "qty": 1}], member=member.name, branch_name=self.home)
		self.assertEqual(frappe.db.get_value("Shop Sale", elsewhere["sale"], "branch"), self.home)

	# ---- stock coming in --------------------------------------------------- #
	def test_stock_coming_in_is_one_pass_through_expense_and_sets_the_cost(self):
		water = self._product("Water", 20.0)
		shake = self._product("Shake", 50.0, cost=25.0)
		pass_through = self._pass_through()

		out = shop.stock_in(
			[{"product": water, "qty": 24, "unit_cost": 11.5}, {"product": shake, "qty": 6, "unit_cost": 30}],
			supplier="SHT Wholesaler",
			payment_mode="UPI",
		)

		self.assertEqual(set(out), {"purchase", "total", "expense"})
		self.assertEqual(out["total"], 456.0, "24 x 11.50 + 6 x 30")
		expense = frappe.get_doc("Expense", out["expense"])
		self.assertEqual(
			(expense.docstatus, expense.category, flt(expense.amount)), (1, shop.STOCK_CATEGORY, 456.0)
		)
		self.assertEqual(
			(expense.vendor, expense.payment_mode, str(expense.date)), ("SHT Wholesaler", "UPI", today())
		)
		self.assertEqual(
			frappe.db.get_value("Expense Category", shop.STOCK_CATEGORY, "pf_bucket"), "Pass-Through"
		)
		self.assertEqual(
			self._pass_through() - pass_through, 45600, "so the shop's Real Revenue is its margin"
		)

		purchase = frappe.get_doc("Shop Purchase", out["purchase"])
		self.assertEqual(
			(flt(purchase.total), purchase.expense, len(purchase.items)), (456.0, out["expense"], 2)
		)
		self.assertEqual((self._stock(water), self._stock(shake)), (24.0, 6.0))
		self.assertEqual(flt(frappe.db.get_value("Shop Product", water, "cost_price")), 11.5)
		self.assertEqual(flt(frappe.db.get_value("Shop Product", shake, "cost_price")), 30.0)
		mine = [p for p in shop.list_products()["products"] if p["name"] in (water, shake)]
		self.assertEqual(sum(p["stock"] * p["cost_price"] for p in mine), 456.0)

		# Stock that cost nothing (a free case from the supplier) is stock, not an expense.
		free = shop.stock_in([{"product": water, "qty": 12, "unit_cost": 0}])
		self.assertIsNone(free["expense"])
		self.assertEqual(self._stock(water), 36.0)
		self.assertEqual(
			flt(frappe.db.get_value("Shop Product", water, "cost_price")), 11.5, "the cost is kept"
		)

		for kwargs in (
			{"items": [{"product": water, "qty": 0, "unit_cost": 5}]},
			{"items": [{"product": "SHT No Such Product", "qty": 1, "unit_cost": 5}]},
			{"items": [{"product": water, "qty": 1, "unit_cost": 5}], "payment_mode": "Barter"},
			{
				"items": [{"product": water, "qty": 1, "unit_cost": 5}],
				"posting_date": add_days(getdate(today()), 1),
			},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(kwargs)):
				shop.stock_in(**kwargs)
		self.assertEqual(self._stock(water), 36.0)

	# ---- counting the fridge ---------------------------------------------- #
	def test_a_count_with_all_the_money_books_the_missing_stock_as_sold(self):
		kiosk, a, b = self._shelf()
		sheet = {line["product"]: line for line in shop.count_sheet(branch=kiosk)["lines"]}
		self.assertEqual(
			(sheet[a]["expected"], sheet[b]["expected"], sheet[a]["sell_price"]), (10.0, 5.0, 20.0)
		)
		cash = self._cash()

		out = shop.record_count(
			[{"product": a, "counted": 6}, {"product": b, "counted": 4}],
			cash_collected=80,
			upi_collected=50,
			branch_name=kiosk,
		)

		self.assertEqual(
			set(out),
			{
				"count",
				"sold_units",
				"sold_value",
				"collected",
				"short",
				"loss_units",
				"loss_value",
				"surplus_units",
				"sale",
			},
		)
		self.assertEqual(
			(out["sold_units"], out["sold_value"], out["collected"], out["short"]), (5.0, 130.0, 130.0, 0.0)
		)
		self.assertEqual((out["loss_units"], out["loss_value"], out["surplus_units"]), (0.0, 0.0, 0.0))
		self.assertEqual((self._stock(a, kiosk), self._stock(b, kiosk)), (6.0, 4.0))
		self.assertEqual([row.kind for row in self._log(a)], ["Stock In", "Counted Sale"])

		sale = frappe.get_doc("Shop Sale", out["sale"])
		self.assertEqual((sale.kind, sale.payment_mode, flt(sale.total)), ("Count", "Cash + UPI", 130.0))
		si = self._invoice(sale.sales_invoice)
		self.assertEqual((flt(si.grand_total), flt(si.outstanding_amount)), (130.0, 0.0))
		self.assertAlmostEqual(self._cash() - cash, calc.to_paise(si.net_total), delta=1)

		today_view = shop.shop_today(branch=kiosk)
		self.assertEqual((today_view["total"], today_view["count"]), (130.0, 1))
		self.assertEqual(today_view["by_mode"], {"Cash": 80.0, "UPI": 50.0})
		self.assertEqual(today_view["sales"][0]["kind"], "Count")
		self.assertIn("4 x SHT Water", today_view["sales"][0]["items_text"])

		count = frappe.get_doc("Shop Count", out["count"])
		self.assertEqual(
			(flt(count.cash_collected), flt(count.upi_collected), count.shop_sale), (80.0, 50.0, out["sale"])
		)
		self.assertEqual(
			sorted((r.expected, r.counted, r.sold) for r in count.items), [(5.0, 4.0, 1.0), (10.0, 6.0, 4.0)]
		)
		after = shop.count_sheet(branch=kiosk)
		self.assertEqual((after["branch"], after["last_count_on"]), (kiosk, today()))
		self.assertEqual(
			{line["product"]: line["expected"] for line in after["lines"] if line["product"] in (a, b)},
			{a: 6.0, b: 4.0},
		)

	def test_a_count_that_is_short_books_only_what_was_collected(self):
		kiosk, a, b = self._shelf()
		cash = self._cash()

		out = shop.record_count(
			[{"product": a, "counted": 6}, {"product": b, "counted": 4}],
			cash_collected=100,
			branch_name=kiosk,
		)

		self.assertEqual(
			(out["sold_units"], out["sold_value"], out["collected"], out["short"]), (5.0, 130.0, 100.0, 30.0)
		)
		si = self._invoice(frappe.db.get_value("Shop Sale", out["sale"], "sales_invoice"))
		self.assertEqual(flt(si.grand_total), 100.0, "the books show the money that came out of the fridge")
		self.assertEqual((flt(si.discount_amount), flt(si.outstanding_amount)), (30.0, 0.0))
		self.assertAlmostEqual(self._cash() - cash, calc.to_paise(si.net_total), delta=1)
		self.assertEqual(shop.shop_today(branch=kiosk)["by_mode"], {"Cash": 100.0})
		self.assertEqual(
			(self._stock(a, kiosk), self._stock(b, kiosk)), (6.0, 4.0), "the stock still left the shelf"
		)
		self.assertEqual(flt(frappe.db.get_value("Shop Count", out["count"], "short")), 30.0)

	def test_a_count_can_declare_stock_lost_rather_than_sold(self):
		kiosk, a, b = self._shelf()
		with self.assertRaises(frappe.ValidationError):
			shop.record_count([{"product": a, "counted": 9, "lost": 2}], cash_collected=0, branch_name=kiosk)

		out = shop.record_count(
			[{"product": a, "counted": 6, "lost": 1}, {"product": b, "counted": 5}],
			cash_collected=60,
			branch_name=kiosk,
		)

		self.assertEqual((out["sold_units"], out["sold_value"], out["short"]), (3.0, 60.0, 0.0))
		self.assertEqual((out["loss_units"], out["loss_value"]), (1.0, 12.0), "written off at what it cost")
		self.assertEqual(
			[(row.kind, row.qty) for row in self._log(a)][1:], [("Counted Sale", -3.0), ("Loss", -1.0)]
		)
		self.assertEqual(len(self._log(b)), 1, "nothing of B moved")
		self.assertEqual(self._stock(a, kiosk), 6.0)

	def test_a_count_with_no_money_is_a_loss_and_posts_no_invoice(self):
		kiosk, a, _b = self._shelf()
		cash = self._cash()

		out = shop.record_count([{"product": a, "counted": 7}], branch_name=kiosk)

		self.assertIsNone(out["sale"])
		self.assertEqual(
			(out["sold_units"], out["sold_value"], out["collected"], out["short"]), (0.0, 0.0, 0.0, 0.0)
		)
		self.assertEqual((out["loss_units"], out["loss_value"]), (3.0, 36.0))
		self.assertEqual([(row.kind, row.qty) for row in self._log(a)][1:], [("Loss", -3.0)])
		self.assertEqual(self._stock(a, kiosk), 7.0)
		self.assertEqual(self._cash(), cash)
		self.assertEqual(shop.shop_today(branch=kiosk)["count"], 0)
		self.assertIsNone(frappe.db.get_value("Shop Count", out["count"], "shop_sale"))

	def test_finding_more_than_expected_is_a_correction(self):
		kiosk, a, _b = self._shelf()
		out = shop.record_count([{"product": a, "counted": 12}], branch_name=kiosk)
		self.assertEqual((out["surplus_units"], out["sold_units"], out["loss_units"]), (2.0, 0.0, 0.0))
		self.assertEqual([(row.kind, row.qty) for row in self._log(a)][1:], [("Correction", 2.0)])
		self.assertEqual(self._stock(a, kiosk), 12.0)

	def test_more_money_than_the_missing_stock_is_worth_is_refused(self):
		kiosk, a, _b = self._shelf()
		counts_before = frappe.db.count("Shop Count", {"branch": kiosk})

		with self.assertRaises(frappe.ValidationError) as refused:
			shop.record_count([{"product": a, "counted": 9}], cash_collected=500, branch_name=kiosk)
		self.assertIn("has probably not been entered", str(refused.exception))
		with self.assertRaises(frappe.ValidationError):
			shop.record_count([{"product": a, "counted": 9}, {"product": a, "counted": 8}], branch_name=kiosk)
		with self.assertRaises(frappe.ValidationError):
			shop.record_count([{"product": a, "counted": -1}], branch_name=kiosk)

		self.assertEqual(self._stock(a, kiosk), 10.0)
		self.assertEqual(frappe.db.count("Shop Count", {"branch": kiosk}), counts_before)
		self.assertEqual(len(self._log(a)), 1)
		# A rupee over is coins, not a mistake.
		coins = shop.record_count([{"product": a, "counted": 9}], cash_collected=21, branch_name=kiosk)
		self.assertEqual((coins["sold_value"], coins["short"]), (20.0, 0.0))
		self.assertEqual(flt(frappe.db.get_value("Shop Sale", coins["sale"], "total")), 20.0)

	# ---- the report -------------------------------------------------------- #
	def test_the_report_sets_sales_before_gst_against_the_cost_recorded_at_the_time(self):
		kiosk = self._kiosk()
		bar = self._product("Protein Bar", 118.0, gst=18 if 18.0 in self.rates else 0)
		shop.stock_in([{"product": bar, "qty": 10, "unit_cost": 60}], branch_name=kiosk)
		first = shop.sell([{"product": bar, "qty": 3}], branch_name=kiosk)
		shop.stock_in([{"product": bar, "qty": 5, "unit_cost": 70}], branch_name=kiosk)
		second = shop.sell([{"product": bar, "qty": 1}], branch_name=kiosk)
		shop.record_count([{"product": bar, "counted": 10}], branch_name=kiosk)  # one gone, no money

		report = shop.shop_report(months=1, branch=kiosk)
		row = next(r for r in report["products"] if r["product"] == bar)
		sales = flt(sum(flt(self._invoice(s["sales_invoice"]).net_total) for s in (first, second)), 2)
		self.assertEqual((row["units"], row["sales"]), (4.0, sales))
		self.assertEqual(row["cost"], 250.0, "three at 60, then one at the new cost of 70")
		self.assertEqual(row["margin"], flt(sales - 250.0, 2))
		self.assertEqual(
			(report["sales"], report["cost"], report["margin"]), (sales, 250.0, flt(sales - 250.0, 2))
		)
		self.assertEqual(report["margin_pct"], flt(100 * (sales - 250.0) / sales, 1))
		self.assertEqual(report["loss_value"], 70.0)
		self.assertEqual(report["stock_value"], 700.0, "ten on the shelf at 70")
		if 18.0 in self.rates:
			self.assertEqual(sales, 400.0, "4 x 118 with 18% inside is 4 x 100")

	# ---- who may do what, and where ---------------------------------------- #
	def test_the_desk_runs_the_shop_but_the_products_are_the_owners(self):
		kiosk, a, _b = self._shelf()

		frappe.set_user(STAFF_USER)
		self.assertIn(a, [p["name"] for p in shop.list_products()["products"]])
		self.assertEqual(shop.sell([{"product": a, "qty": 1}], branch_name=kiosk)["total"], 20.0)
		self.assertTrue(
			shop.stock_in([{"product": a, "qty": 6, "unit_cost": 12}], branch_name=kiosk)["expense"]
		)
		counted = shop.record_count([{"product": a, "counted": 14}], cash_collected=20, branch_name=kiosk)
		self.assertEqual(counted["sold_units"], 1.0)
		self.assertTrue(shop.shop_today(branch=kiosk)["count"])
		self.assertTrue(shop.shop_report(branch=kiosk)["products"])
		with self.assertRaises(frappe.PermissionError):
			shop.save_product("SHT Staff Product", 10)
		with self.assertRaises(frappe.PermissionError):
			shop.save_product(sell_price=1, name=a)

		frappe.set_user(VISITOR_USER)
		for call in (
			lambda: shop.list_products(),
			lambda: shop.sell([{"product": a, "qty": 1}]),
			lambda: shop.stock_in([{"product": a, "qty": 1, "unit_cost": 1}]),
			lambda: shop.count_sheet(),
			lambda: shop.record_count([{"product": a, "counted": 1}]),
			lambda: shop.shop_today(),
			lambda: shop.shop_report(),
			lambda: shop.save_product("SHT Visitor Product", 10),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_stock_and_sales_follow_the_branch(self):
		kiosk = self._kiosk()
		water = self._product("Water", 20.0)
		shop.stock_in([{"product": water, "qty": 10, "unit_cost": 12}], branch_name=kiosk)
		shop.stock_in([{"product": water, "qty": 4, "unit_cost": 12}], branch_name=self.home)
		at_home = shop.sell([{"product": water, "qty": 1}], branch_name=self.home)

		def stock(**kwargs):
			return next(p["stock"] for p in shop.list_products(**kwargs)["products"] if p["name"] == water)

		self.assertEqual((stock(branch=kiosk), stock(branch=self.home), stock()), (10.0, 3.0, 13.0))
		self.assertNotIn(at_home["sale"], [s["name"] for s in shop.shop_today(branch=kiosk)["sales"]])

		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": MANAGER_USER,
				"allow": "Business Branch",
				"for_value": kiosk,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(MANAGER_USER)
		self.assertEqual(stock(), 10.0, "a kiosk manager sees the kiosk's shelf")
		self.assertEqual(shop.count_sheet()["branch"], kiosk)
		mine = shop.sell([{"product": water, "qty": 2}])
		self.assertEqual(frappe.db.get_value("Shop Sale", mine["sale"], "branch"), kiosk)
		self.assertEqual([s["name"] for s in shop.shop_today()["sales"]], [mine["sale"]])
		for call in (
			lambda: shop.sell([{"product": water, "qty": 1}], branch_name=self.home),
			lambda: shop.stock_in([{"product": water, "qty": 1, "unit_cost": 1}], branch_name=self.home),
			lambda: shop.list_products(branch=self.home),
			lambda: shop.count_sheet(branch=self.home),
			lambda: shop.shop_today(branch=self.home),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
