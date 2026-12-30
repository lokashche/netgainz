# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The shop — water, drinks, snacks, shakes, supplements sold over a counter or out of
a fridge or machine.

Light on purpose. This is NOT ERPNext's Stock module: no warehouses, no valuation, no
stock ledger. A counter must never be told "negative stock" by a computer while the
bottle is in the customer's hand, and a gym or turf owner should not have to learn
what a warehouse is to sell water. Three ideas carry all of it:

* **Stock is a log, and stock on hand is its sum.** Every movement is one line in
  ``Shop Stock Entry`` — plus for stock coming in, minus for a sale, a loss, a
  correction. Nothing is ever incremented in place, so the figure can always be
  explained line by line and cannot drift. A sale that takes a product below zero
  goes through, with a warning: the stock that came in simply has not been entered.
* **The money is on the existing rails.** A sale is one submitted Sales Invoice and
  its Payment Entry in the same action (``packs._sell``'s shape), so it reaches
  Profit First, the dashboard and the reports the way every other rupee does — and
  no Profit First code knows the shop exists. The price on the label is the price
  paid: GST is always INSIDE it, at each product's own rate.
* **Stock bought is Pass-Through.** A stock-in files one Expense in the "Shop stock"
  category, tagged Pass-Through, so the shop's Real Revenue is its margin and not
  its takings.

A fridge or vending machine has no till. Nobody rings up each bottle, so the sale is
worked out backwards from a **count**: what should be there, less what is there, was
either sold or lost. The books then record what was actually collected — never what
ought to have been — and the gap is shown as short.
"""

from __future__ import annotations

import frappe
from frappe.utils import add_months, cint, flt, get_datetime, get_first_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import branch, currency, payment_modes, period_lock

# The same module, for functions whose ``branch`` argument shadows the name above.
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting.provisioning import (
	_ROOT_ITEM_GROUP,
	DEFAULT_ITEM_GROUP,
	DEFAULT_UOM,
	_company,
	_resolve,
)
from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates, item_tax_template
from netgainz.net_gainz.operations import bookings, packs

STOCK_CATEGORY = "Shop stock"
PRODUCT_ITEM_GROUP = "Products"

STOCK_IN = "Stock In"
SALE = "Sale"
COUNTED_SALE = "Counted Sale"
LOSS = "Loss"
CORRECTION = "Correction"

# Coins: a count may be over by up to this much before it is called a mistake.
OVER_TOLERANCE = 1.0
EPSILON = 0.005

PRODUCT_FIELDS = [
	"name",
	"product_name",
	"is_active",
	"sell_price",
	"cost_price",
	"gst_rate",
	"gst_hsn_code",
	"low_stock_at",
	"item",
]


# --------------------------------------------------------------------------- #
# provisioning (silent — ERPNext is an engine, not a UI)
# --------------------------------------------------------------------------- #
def provision_product(product) -> str | None:
	"""Ensure the product has its sellable, NON-stock Item, carrying its tax code and
	the Item Tax Template that bills its GST rate. Returns the Item name.

	Kept in step on every save: a product whose rate changes from 18% to 5% must bill
	at 5% from the next sale on.
	"""
	if isinstance(product, str):
		product = frappe.get_doc("Shop Product", product)
	company = _company()
	if not company or not product.gst_hsn_code:
		return None

	name = product.get("item") if product.get("item") and frappe.db.exists("Item", product.item) else None
	name = name or (product.name if frappe.db.exists("Item", product.name) else None)
	if name:
		item = frappe.get_doc("Item", name)
	else:
		item = frappe.new_doc("Item")
		item.item_code = product.name
		item.item_group = _resolve("Item Group", PRODUCT_ITEM_GROUP, None) or _resolve(
			"Item Group", DEFAULT_ITEM_GROUP, _ROOT_ITEM_GROUP
		)
		item.stock_uom = (
			DEFAULT_UOM
			if frappe.db.exists("UOM", DEFAULT_UOM)
			else (frappe.db.get_single_value("Stock Settings", "stock_uom") or DEFAULT_UOM)
		)
		# No warehouse, no valuation: stock is the shop's own log.
		item.is_stock_item = 0
		item.is_sales_item = 1
		item.is_purchase_item = 0
		item.include_item_in_manufacturing = 0

	template = item_tax_template(product.gst_rate, company)
	wanted = [template] if template else []
	changed = item.is_new() or item.item_name != product.product_name
	changed = changed or item.get("gst_hsn_code") != product.gst_hsn_code
	changed = changed or [row.item_tax_template for row in item.get("taxes") or []] != wanted
	if changed:
		item.item_name = product.product_name
		item.gst_hsn_code = product.gst_hsn_code
		item.set("taxes", [{"item_tax_template": t} for t in wanted])
		item.flags.ignore_permissions = True
		item.save()
	if product.get("item") != item.name:
		product.db_set("item", item.name, update_modified=False)
	return item.name


def on_product_update(doc, method=None):
	"""``on_update`` doc_event for Shop Product. Idempotent, best-effort."""
	if frappe.flags.in_install:
		return
	try:
		provision_product(doc)
	except Exception:
		frappe.log_error(title="Shop Product provisioning failed")


def ensure_stock_category(company) -> str:
	"""The one category stock bought for the shop is filed under. Idempotent."""
	from netgainz.net_gainz.doctype.expense.expense import _provision_category_account

	if not frappe.db.exists("Expense Category", STOCK_CATEGORY):
		frappe.get_doc(
			{
				"doctype": "Expense Category",
				"category_name": STOCK_CATEGORY,
				"pf_bucket": "Pass-Through",
				"description": "Stock bought to sell in the shop. Comes off Real Revenue, so what is left is the margin.",
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_value("Expense Category", STOCK_CATEGORY, "expense_account"):
		_provision_category_account(STOCK_CATEGORY, company)
	return STOCK_CATEGORY


# --------------------------------------------------------------------------- #
# small readers
# --------------------------------------------------------------------------- #
def _company_or_throw() -> str:
	company = _company()
	if not company:
		frappe.throw("No default Company is set. Create or set a Company in ERPNext first.")
	return company


def _desk_branch(branch_name, company) -> str | None:
	"""The branch a sale, a delivery or a count belongs to: the one named, else the
	default — or, for a login limited to its own branch, that branch."""
	if branch_name:
		if not frappe.db.exists("Business Branch", branch_name):
			frappe.throw(f"There is no branch called {branch_name}.")
		branch_mod.scope(branch_name)
		return branch_name
	default = branch.ensure_default_branch(company)
	allowed = branch_mod.allowed_branches()
	if allowed and default not in allowed:
		return allowed[0]
	return default


def stock_levels(branches=None) -> dict[str, float]:
	"""``{product: units on hand}`` — the log, added up. ``branches`` narrows it."""
	rows = frappe.get_all(
		"Shop Stock Entry",
		filters=branch_mod.filter_by_branch({}, branches),
		fields=["product", "sum(qty) as qty"],
		group_by="product",
		limit_page_length=0,
	)
	return {row.product: flt(row.qty, 3) for row in rows}


def _log(product, qty, kind, unit_cost, day, branch_name, reference=None, note=None) -> None:
	frappe.get_doc(
		{
			"doctype": "Shop Stock Entry",
			"product": product,
			"qty": qty,
			"kind": kind,
			"unit_cost": flt(unit_cost),
			"posting_date": day,
			"branch": branch_name,
			"reference_doctype": reference.doctype if reference else None,
			"reference_name": reference.name if reference else None,
			"note": note,
		}
	).insert(ignore_permissions=True)


def _rows(items, what) -> list[dict]:
	"""``items`` as the app sends it: a list, or the same list as a JSON string."""
	rows = frappe.parse_json(items) if isinstance(items, str) else items
	if not isinstance(rows, list) or not rows:
		frappe.throw(f"Nothing was entered. Add at least one product to {what}.")
	return [frappe._dict(row) for row in rows]


def _product(name):
	if not name or not frappe.db.exists("Shop Product", name):
		frappe.throw(f"There is no product called {name}.")
	return frappe.get_doc("Shop Product", name)


def _whole(value, product_name, what) -> float:
	"""Units are whole things — a bottle, a bar. (ERPNext's own unit refuses fractions.)"""
	number = flt(value)
	if number != int(number):
		frappe.throw(f"{product_name}: {what} must be a whole number.")
	return float(int(number))


def _product_row(product, levels) -> dict:
	stock = flt(levels.get(product.name, 0.0))
	low_at = cint(product.low_stock_at)
	return {
		"name": product.name,
		"product_name": product.product_name,
		"is_active": cint(product.is_active),
		"sell_price": flt(product.sell_price),
		"cost_price": flt(product.cost_price),
		"gst_rate": flt(product.gst_rate),
		"gst_hsn_code": product.gst_hsn_code,
		"low_stock_at": low_at,
		"stock": stock,
		"low": bool(low_at > 0 and stock <= low_at),
	}


def _stock_value(products, levels) -> float:
	"""What the stock on hand cost — units actually there, at each product's latest cost."""
	return flt(sum(max(0.0, flt(levels.get(p.name, 0.0))) * flt(p.cost_price) for p in products), 2)


# --------------------------------------------------------------------------- #
# the money (one Sales Invoice, paid in the same action)
# --------------------------------------------------------------------------- #
def _invoice(customer, lines, cost_center, company, remarks, discount=0.0):
	"""A submitted Sales Invoice for ``lines`` (``{product, item, qty, rate}``).

	The label price is the price: every tax row is "included in the rate", each line
	is billed at its own product's GST rate through its Item Tax Template, and the
	total is NOT rounded to the rupee — it is the sum of the labels, to the paisa.
	``discount`` comes off the grand total (a count that collected less than it
	should have: the books must show what was received).
	"""
	day = getdate(today())
	si = frappe.new_doc("Sales Invoice")
	si.customer = customer
	si.company = company
	si.set_posting_time = 1
	si.posting_date = day
	si.due_date = day
	si.cost_center = cost_center
	si.remarks = remarks
	si.disable_rounded_total = 1
	for line in lines:
		si.append(
			"items",
			{"item_code": line.item, "qty": line.qty, "rate": flt(line.rate), "cost_center": cost_center},
		)
	si.set_missing_values(for_validate=True)
	currency.pin_to_company_currency(si, company)
	if si.taxes_and_charges and not si.get("taxes"):
		si.set_taxes()
	for tax in si.get("taxes") or []:
		if tax.charge_type != "Actual":
			tax.included_in_print_rate = 1
	# Named outright, after set_missing_values: ERPNext picks an item's template by
	# matching the invoice's tax category, and would fall back to the invoice's own
	# rate for a product whose template carries no category.
	for row, line in zip(si.items, lines, strict=True):
		row.item_tax_template = line.tax_template
	if flt(discount) > 0:
		si.apply_discount_on = "Grand Total"
		si.discount_amount = flt(discount, 2)
	si.insert(ignore_permissions=True)
	si.submit()
	return si


def _sale_record(kind, lines, si, payment_mode, payment_entry, branch_name, **fields):
	return frappe.get_doc(
		{
			"doctype": "Shop Sale",
			"posting_date": getdate(today()),
			"kind": kind,
			"branch": branch_name,
			"total": flt(si.grand_total),
			"payment_mode": payment_mode,
			"sales_invoice": si.name,
			"payment_entry": payment_entry,
			"items": [{"product": line.product, "qty": line.qty, "rate": flt(line.rate)} for line in lines],
			**fields,
		}
	).insert(ignore_permissions=True)


def _billable(product) -> frappe._dict:
	"""What an invoice line needs from a product, provisioning its Item if need be."""
	item = provision_product(product)
	if not item:
		frappe.throw(
			f"{product.product_name} cannot be sold yet (no tax code). Set one on it, or in Settings."
		)
	return frappe._dict(
		product=product.name,
		product_name=product.product_name,
		item=item,
		tax_template=item_tax_template(product.gst_rate),
		cost_price=flt(product.cost_price),
	)


# --------------------------------------------------------------------------- #
# products
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def list_products(branch=None, include_inactive=0) -> dict:
	"""Every product with its stock on hand (in the branch scope), which GST rates the
	business can bill, and what the stock on the shelf cost."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	products = frappe.get_all(
		"Shop Product",
		filters={} if cint(include_inactive) else {"is_active": 1},
		fields=PRODUCT_FIELDS,
		order_by="is_active desc, product_name asc",
		limit_page_length=0,
	)
	levels = stock_levels(branch_mod.scope(branch))
	rows = [_product_row(p, levels) for p in products]
	return {
		"products": rows,
		"tax_rates": billable_tax_rates(_company()),
		"stock_value": _stock_value(products, levels),
		"low_count": sum(1 for r in rows if r["low"] and r["is_active"]),
	}


@frappe.whitelist(methods=["POST"])
def save_product(
	product_name=None,
	sell_price=None,
	cost_price=0,
	gst_rate=0,
	gst_hsn_code=None,
	low_stock_at=0,
	is_active=1,
	name=None,
) -> dict:
	"""Owner: add a product, or (``name`` given) change it. A product is not renamed:
	its name is the name on every invoice line it has ever been sold on."""
	permissions.require_role(permissions.GYM_OWNER)

	if name:
		doc = _product(name)
	else:
		doc = frappe.new_doc("Shop Product")
		doc.product_name = product_name
	doc.sell_price = flt(sell_price)
	doc.cost_price = flt(cost_price)
	doc.gst_rate = flt(gst_rate)
	doc.gst_hsn_code = gst_hsn_code or doc.get("gst_hsn_code")
	doc.low_stock_at = cint(low_stock_at)
	doc.is_active = cint(is_active)
	doc.save(ignore_permissions=True)
	return _product_row(doc, stock_levels(branch_mod.scope(None)))


# --------------------------------------------------------------------------- #
# selling over the counter
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
def sell(
	items,
	payment_mode="Cash",
	customer_name=None,
	member=None,
	branch_name=None,
	notes=None,
	customer=None,
) -> dict:
	"""Ring up a sale: one invoice with a line per product, paid in full, in one tap.

	``items`` is ``[{product, qty, rate?}]``; ``rate`` overrides the label price for
	that line. ``member`` bills the member's own account (and takes the member's
	branch unless one is named), ``customer`` a saved customer; otherwise the shared
	walk-in Customer. Never refused for lack of stock — a product driven below zero is named in ``warnings``."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	company = _company_or_throw()
	currency.assert_paise_safe(company)
	period_lock.assert_postable(getdate(today()), company)
	payment_mode = bookings._payment_mode(payment_mode)

	merged: dict[tuple, frappe._dict] = {}
	for raw in _rows(items, "the sale"):
		product = _product(raw.get("product"))
		if not cint(product.is_active):
			frappe.throw(f"{product.product_name} is switched off and is not for sale.")
		qty = _whole(raw.get("qty"), product.product_name, "the quantity")
		if qty <= 0:
			frappe.throw(f"{product.product_name}: how many? The quantity must be more than zero.")
		rate = flt(raw.get("rate")) if raw.get("rate") not in (None, "") else flt(product.sell_price)
		if rate <= 0:
			frappe.throw(f"{product.product_name}: the price must be greater than zero.")
		key = (product.name, rate)
		if key in merged:
			merged[key].qty += qty
		else:
			merged[key] = frappe._dict(_billable(product), qty=qty, rate=rate)
	lines = list(merged.values())

	saved = packs.saved_customer(customer) if customer and not member else None
	if saved:
		member, customer_name = saved.member, saved.customer_name
	member_name = None
	if member:
		if not frappe.db.exists("Member", member):
			frappe.throw(f"Member {member} does not exist.")
		branch_mod.assert_can_see("Member", member)
		member_name, customer, member_branch = frappe.db.get_value(
			"Member", member, ["full_name", "customer", "branch"]
		)
		if not customer:
			frappe.throw(
				f"{member_name} cannot be billed yet. Open and save the member once, then try again."
			)
		branch_name = branch_name or member_branch
	else:
		customer = saved.name if saved else packs._ensure_walkin_customer(company)
	branch_name = _desk_branch(branch_name, company)
	cost_center = branch.branch_cost_center(branch_name, company)
	who = member_name or (customer_name or "").strip() or None

	save_point = "shop_sale"
	frappe.db.savepoint(save_point)
	try:
		si = _invoice(
			customer, lines, cost_center, company, f"NetGainz: shop sale{f', {who}' if who else ''}"
		)
		payment_entry = bookings._receive(si.name, flt(si.grand_total), payment_mode, cost_center, company)
		sale = _sale_record(
			"Counter",
			lines,
			si,
			payment_mode,
			payment_entry,
			branch_name,
			customer_name=who,
			member=member,
			notes=notes,
		)
		for line in lines:
			_log(line.product, -line.qty, SALE, line.cost_price, sale.posting_date, branch_name, sale)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise

	levels = stock_levels([branch_name] if branch_name else None)
	warnings = [
		f"{line.product_name}: {abs(levels.get(line.product, 0.0)):g} more sold than the stock on record. "
		"Enter the stock that came in."
		for line in lines
		if levels.get(line.product, 0.0) < 0
	]
	return {
		"sale": sale.name,
		"total": flt(si.grand_total),
		"units": sum(line.qty for line in lines),
		"sales_invoice": si.name,
		"payment_entry": payment_entry,
		"warnings": list(dict.fromkeys(warnings)),
	}


# --------------------------------------------------------------------------- #
# stock coming in
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
def stock_in(
	items, supplier=None, posting_date=None, payment_mode="Cash", branch_name=None, notes=None
) -> dict:
	"""Stock arrived: ``items`` is ``[{product, qty, unit_cost}]``.

	Adds to the log, remembers each product's latest cost, and files ONE submitted
	Expense in "Shop stock" for the lot — Pass-Through, so the shop's Real Revenue is
	its margin."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	company = _company_or_throw()
	day = getdate(posting_date or today())
	if day > getdate(today()):
		frappe.throw("Stock cannot arrive on a date in the future.")
	payment_mode = (payment_mode or "Cash").strip()
	if payment_mode not in payment_modes.PAYMENT_MODES:
		frappe.throw(f"{payment_mode} is not a way this business pays. Use Cash, UPI, Card or Bank Transfer.")

	lines = []
	for raw in _rows(items, "the stock coming in"):
		product = _product(raw.get("product"))
		qty = _whole(raw.get("qty"), product.product_name, "the quantity")
		if qty <= 0:
			frappe.throw(f"{product.product_name}: how many came in? The quantity must be more than zero.")
		unit_cost = flt(raw.get("unit_cost"))
		if unit_cost < 0:
			frappe.throw(f"{product.product_name}: the cost cannot be less than zero.")
		lines.append(frappe._dict(product=product.name, qty=qty, unit_cost=unit_cost))
	total = flt(sum(line.qty * line.unit_cost for line in lines), 2)
	branch_name = _desk_branch(branch_name, company)

	save_point = "shop_stock_in"
	frappe.db.savepoint(save_point)
	try:
		purchase = frappe.get_doc(
			{
				"doctype": "Shop Purchase",
				"posting_date": day,
				"supplier": supplier,
				"branch": branch_name,
				"payment_mode": payment_mode,
				"items": [
					{"product": line.product, "qty": line.qty, "unit_cost": line.unit_cost} for line in lines
				],
				"notes": notes,
			}
		).insert(ignore_permissions=True)

		expense = None
		if total > 0:
			doc = frappe.get_doc(
				{
					"doctype": "Expense",
					"date": day,
					"category": ensure_stock_category(company),
					"amount": total,
					"payment_mode": payment_mode,
					"vendor": supplier,
					"branch": branch_name,
					"company": company,
					"notes": f"Shop stock ({purchase.name})",
				}
			)
			doc.flags.ignore_permissions = True
			doc.insert()
			doc.submit()
			expense = doc.name
			purchase.db_set("expense", expense, update_modified=False)

		for line in lines:
			_log(line.product, line.qty, STOCK_IN, line.unit_cost, day, branch_name, purchase)
			if line.unit_cost > 0:
				frappe.db.set_value("Shop Product", line.product, "cost_price", line.unit_cost)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise

	return {"purchase": purchase.name, "total": total, "expense": expense}


# --------------------------------------------------------------------------- #
# counting a fridge or machine
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def count_sheet(branch=None) -> dict:
	"""What the log says should be there, product by product, at ONE branch — the
	branch named, else the one a count would be recorded at. A count is of a physical
	shelf, so unlike the other reads this never adds branches together."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	branch_name = _desk_branch(branch, _company_or_throw())
	levels = stock_levels([branch_name] if branch_name else None)
	products = frappe.get_all(
		"Shop Product",
		filters={"is_active": 1},
		fields=["name", "product_name", "sell_price"],
		order_by="product_name asc",
		limit_page_length=0,
	)
	last = frappe.get_all(
		"Shop Count",
		filters={"branch": branch_name} if branch_name else {},
		fields=["max(posting_date) as last"],
	)
	return {
		"branch": branch_name,
		"lines": [
			{
				"product": p.name,
				"product_name": p.product_name,
				"sell_price": flt(p.sell_price),
				"expected": flt(levels.get(p.name, 0.0)),
			}
			for p in products
		],
		"last_count_on": str(last[0].last) if last and last[0].last else None,
	}


@frappe.whitelist(methods=["POST"])
def record_count(counts, cash_collected=0, upi_collected=0, branch_name=None, notes=None) -> dict:
	"""Count the shelf and bank what it took.

	``counts`` is ``[{product, counted, lost?}]``. For each product, what the log
	expects less what was counted is *missing*: ``lost`` of those (spoiled, damaged)
	are written off, the rest were sold. The invoice is for the units sold, and its
	total is brought to what was actually collected — the books record money
	received, and the gap is reported as ``short``. Nothing collected at all means
	nothing was sold: every missing unit is a loss and no invoice is raised. More
	collected than the missing stock is worth is refused: stock that came in has
	almost certainly not been entered. More counted than expected is a correction.
	"""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	company = _company_or_throw()
	currency.assert_paise_safe(company)
	day = getdate(today())
	period_lock.assert_postable(day, company)

	cash, upi = flt(cash_collected, 2), flt(upi_collected, 2)
	if cash < 0 or upi < 0:
		frappe.throw("Money collected cannot be less than zero.")
	collected = flt(cash + upi, 2)
	branch_name = _desk_branch(branch_name, company)
	levels = stock_levels([branch_name] if branch_name else None)

	rows, seen = [], set()
	for raw in _rows(counts, "the count"):
		product = _product(raw.get("product"))
		if product.name in seen:
			frappe.throw(f"{product.product_name} is in the count twice.")
		seen.add(product.name)
		counted = _whole(raw.get("counted"), product.product_name, "the number counted")
		lost = _whole(raw.get("lost") or 0, product.product_name, "the number lost")
		if counted < 0 or lost < 0:
			frappe.throw(f"{product.product_name}: a count cannot be less than zero.")
		expected = flt(levels.get(product.name, 0.0))
		missing = max(0.0, expected - counted)
		if lost > missing:
			frappe.throw(
				f"{product.product_name}: {lost:g} cannot be lost when only {missing:g} "
				f"{'is' if missing == 1 else 'are'} missing."
			)
		rows.append(
			frappe._dict(
				product=product,
				expected=expected,
				counted=counted,
				sold=missing - lost,
				lost=lost,
				surplus=max(0.0, counted - expected),
			)
		)

	sold_value = flt(sum(r.sold * flt(r.product.sell_price) for r in rows), 2)
	if collected <= 0:
		# No money came out of it, so nothing was sold: what is missing is gone.
		for r in rows:
			r.lost, r.sold = r.lost + r.sold, 0.0
		sold_value = 0.0
	elif collected > sold_value + OVER_TOLERANCE:
		frappe.throw(
			f"{collected:,.2f} was collected, but the stock that is missing is only worth "
			f"{sold_value:,.2f}. Stock that came in has probably not been entered. "
			"Enter it, then count again."
		)
	takings = min(collected, sold_value)
	short = flt(sold_value - takings, 2)

	cost_center = branch.branch_cost_center(branch_name, company)
	save_point = "shop_count"
	frappe.db.savepoint(save_point)
	try:
		sale = None
		lines = [
			frappe._dict(_billable(r.product), qty=r.sold, rate=flt(r.product.sell_price))
			for r in rows
			if r.sold > 0
		]
		if lines and takings > 0:
			si = _invoice(
				packs._ensure_walkin_customer(company),
				lines,
				cost_center,
				company,
				"NetGainz: shop sales worked out from a stock count",
				discount=short,
			)
			# Digital money is exact; whatever else the invoice comes to is the cash.
			by_upi = min(upi, flt(si.grand_total))
			by_cash = flt(flt(si.grand_total) - by_upi, 2)
			entries = [
				bookings._receive(si.name, amount, mode, cost_center, company)
				for mode, amount in (("UPI", by_upi), ("Cash", by_cash))
				if amount > 0
			]
			mode = " + ".join(m for m, amount in (("Cash", by_cash), ("UPI", by_upi)) if amount > 0)
			sale = _sale_record("Count", lines, si, mode, entries[0] if entries else None, branch_name)

		count = frappe.get_doc(
			{
				"doctype": "Shop Count",
				"posting_date": day,
				"branch": branch_name,
				"cash_collected": cash,
				"upi_collected": upi,
				"sold_value": sold_value,
				"short": short,
				"shop_sale": sale.name if sale else None,
				"items": [
					{
						"product": r.product.name,
						"expected": r.expected,
						"counted": r.counted,
						"sold": r.sold,
						"lost": r.lost,
						"surplus": r.surplus,
					}
					for r in rows
				],
				"notes": notes,
			}
		).insert(ignore_permissions=True)

		for r in rows:
			cost = flt(r.product.cost_price)
			if r.sold > 0:
				_log(r.product.name, -r.sold, COUNTED_SALE, cost, day, branch_name, count)
			if r.lost > 0:
				_log(r.product.name, -r.lost, LOSS, cost, day, branch_name, count)
			if r.surplus > 0:
				_log(r.product.name, r.surplus, CORRECTION, cost, day, branch_name, count)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise

	return {
		"count": count.name,
		"sold_units": sum(r.sold for r in rows),
		"sold_value": sold_value,
		"collected": collected,
		"short": short,
		"loss_units": sum(r.lost for r in rows),
		"loss_value": flt(sum(r.lost * flt(r.product.cost_price) for r in rows), 2),
		"surplus_units": sum(r.surplus for r in rows),
		"sale": sale.name if sale else None,
	}


# --------------------------------------------------------------------------- #
# today, and how the shop is doing
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def shop_today(branch=None) -> dict:
	"""Today's shop sales, newest first, with the takings by how they were paid."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	day = getdate(today())
	sales = frappe.get_all(
		"Shop Sale",
		filters=branch_mod.filter_by_branch({"posting_date": day}, branch_mod.scope(branch)),
		fields=[
			"name",
			"creation",
			"total",
			"payment_mode",
			"kind",
			"sales_invoice",
			"member_name",
			"customer_name",
		],
		order_by="creation desc",
		limit_page_length=0,
	)
	names = [s.name for s in sales]
	lines: dict[str, list] = {}
	if names:
		product_names = dict(frappe.get_all("Shop Product", fields=["name", "product_name"], as_list=True))
		for row in frappe.get_all(
			"Shop Sale Item",
			filters={"parent": ["in", names], "parenttype": "Shop Sale"},
			fields=["parent", "product", "qty"],
			order_by="parent asc, idx asc",
			limit_page_length=0,
		):
			lines.setdefault(row.parent, []).append(
				f"{flt(row.qty):g} x {product_names.get(row.product, row.product)}"
			)

	by_mode: dict[str, float] = {}
	invoices = [s.sales_invoice for s in sales if s.sales_invoice]
	if invoices:
		for mode, amount in frappe.db.sql(
			"""
			SELECT pe.mode_of_payment, SUM(per.allocated_amount)
			FROM `tabPayment Entry Reference` per
			INNER JOIN `tabPayment Entry` pe ON pe.name = per.parent
			WHERE pe.docstatus = 1
			  AND per.reference_doctype = 'Sales Invoice'
			  AND per.reference_name IN %(invoices)s
			GROUP BY pe.mode_of_payment
			""",
			{"invoices": tuple(invoices)},
		):
			by_mode[mode or "Cash"] = flt(amount, 2)

	return {
		"date": str(day),
		"total": flt(sum(flt(s.total) for s in sales), 2),
		"count": len(sales),
		"by_mode": by_mode,
		"sales": [
			{
				"name": s.name,
				"time": get_datetime(s.creation).strftime("%H:%M"),
				"total": flt(s.total),
				"payment_mode": s.payment_mode,
				"kind": s.kind,
				"items_text": ", ".join(lines.get(s.name, [])),
				"member_name": s.member_name,
				"customer_name": s.customer_name,
			}
			for s in sales
		],
	}


@frappe.whitelist()
def shop_report(months=1, branch=None) -> dict:
	"""The shop over the last ``months`` months, up to today: sales (GST left out),
	what the units sold cost — at the cost recorded on each log line when it was
	sold — the margin between them, stock written off, and what is on the shelf."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	until = getdate(today())
	since = add_months(get_first_day(until), -(max(1, min(cint(months) or 1, 36)) - 1))
	branches = branch_mod.scope(branch)

	products = frappe.get_all("Shop Product", fields=PRODUCT_FIELDS, limit_page_length=0)
	by_item = {p.item: p.name for p in products if p.item}
	report = {
		p.name: {"product": p.name, "product_name": p.product_name, "units": 0.0, "sales": 0.0, "cost": 0.0}
		for p in products
	}

	# Sales before GST, straight off the invoice lines the shop raised.
	sales = frappe.get_all(
		"Shop Sale",
		filters=branch_mod.filter_by_branch(
			[["posting_date", "between", [since, until]], ["sales_invoice", "is", "set"]], branches
		),
		pluck="sales_invoice",
		limit_page_length=0,
	)
	if sales:
		for item_code, net in frappe.db.sql(
			"""
			SELECT item_code, SUM(base_net_amount)
			FROM `tabSales Invoice Item`
			WHERE parent IN %(invoices)s AND docstatus = 1
			GROUP BY item_code
			""",
			{"invoices": tuple(sales)},
		):
			if by_item.get(item_code) in report:
				report[by_item[item_code]]["sales"] += flt(net)

	# Units and their cost, from the log.
	loss_value = 0.0
	for row in frappe.get_all(
		"Shop Stock Entry",
		filters=branch_mod.filter_by_branch(
			[["posting_date", "between", [since, until]], ["kind", "in", [SALE, COUNTED_SALE, LOSS]]],
			branches,
		),
		fields=["product", "kind", "qty", "unit_cost"],
		limit_page_length=0,
	):
		units, cost = -flt(row.qty), -flt(row.qty) * flt(row.unit_cost)
		if row.kind == LOSS:
			loss_value += cost
		elif row.product in report:
			report[row.product]["units"] += units
			report[row.product]["cost"] += cost

	rows = []
	for r in report.values():
		if not (r["units"] or r["sales"]):
			continue
		rows.append(
			{
				**r,
				"units": flt(r["units"], 3),
				"sales": flt(r["sales"], 2),
				"cost": flt(r["cost"], 2),
				"margin": flt(r["sales"] - r["cost"], 2),
			}
		)
	rows.sort(key=lambda r: -r["sales"])
	total_sales = flt(sum(r["sales"] for r in rows), 2)
	total_cost = flt(sum(r["cost"] for r in rows), 2)
	margin = flt(total_sales - total_cost, 2)
	return {
		"since": str(since),
		"until": str(until),
		"sales": total_sales,
		"cost": total_cost,
		"margin": margin,
		"margin_pct": flt(100 * margin / total_sales, 1) if total_sales else 0.0,
		"loss_value": flt(loss_value, 2),
		"stock_value": _stock_value(products, stock_levels(branches)),
		"products": rows,
	}
