# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Goods held in stock: what is here, what is promised, what is still free.

Stock is ERPNext's own (``Bin`` and the stock ledger), valued at the average cost of
what is held. A gym's fridge does not use this; see ``operations.shop`` for why.
"""

import frappe
from frappe.utils import cint, flt

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, stock_setup
from netgainz.net_gainz.accounting.provisioning import _ROOT_ITEM_GROUP, _resolve
from netgainz.net_gainz.doctype.customer_order.customer_order import CONFIRMED
from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates, item_tax_template
from netgainz.net_gainz.operations import photos
from netgainz.net_gainz.operations.bookings import _company_or_throw


def is_owner() -> bool:
	"""May this login correct, cancel and refund? Staff may not."""
	return bool({permissions.GYM_OWNER, permissions.SYSTEM_MANAGER} & set(frappe.get_roles()))


# --------------------------------------------------------------------------- #
# HSN codes
# --------------------------------------------------------------------------- #
def hsn_digits() -> int:
	"""The fewest digits an HSN code may have here. The law sets it by last year's turnover."""
	return (
		cint(frappe.db.get_single_value("Business Settings", "hsn_digits"))
		or cint(frappe.db.get_single_value("GST Settings", "min_hsn_digits"))
		or 4
	)


def hsn_short(code) -> bool:
	"""A service's code (SAC, beginning 99) has six digits at most, whatever goods need."""
	need = hsn_digits()
	return len(code or "") < (min(need, 6) if (code or "").startswith("99") else need)


def check_hsn(code, item=None) -> str:
	code = "".join((code or "").split())
	about = f"{item}: " if item else ""
	if not code:
		frappe.throw(f"{about}Enter the HSN/SAC code.")
	if code.isdigit() and hsn_short(code):
		need = min(hsn_digits(), 6) if code.startswith("99") else hsn_digits()
		longer = [
			c
			for c in frappe.get_all(
				"GST HSN Code",
				filters={"name": ["like", f"{code}%"]},
				pluck="name",
				order_by="name asc",
				limit_page_length=0,
			)
			if len(c) == need
		][:5]
		hint = f" For example: {', '.join(longer)}." if longer else ""
		frappe.throw(
			f"{about}HSN/SAC code {code} is too short. This business needs at least {need} digits.{hint}"
		)
	if not frappe.db.exists("GST HSN Code", code):
		frappe.throw(f"{about}{code} is not a valid HSN/SAC code.")
	return code


def renew_hsn(rows) -> None:
	"""A code copied from an older order or invoice may be shorter than the business uses
	now. Those lines take the item's own code."""
	for row in rows:
		if hsn_short(row.gst_hsn_code):
			code = frappe.db.get_value("Item", row.item_code, "gst_hsn_code")
			row.gst_hsn_code = check_hsn(code, row.item_name)


def with_short_hsn() -> list[dict]:
	"""Items that cannot be sold until their code has enough digits."""
	return [
		g
		for g in frappe.get_all(
			"Goods Item",
			filters={"is_active": 1},
			fields=["name", "goods_name", "gst_hsn_code"],
			order_by="goods_name asc",
			limit_page_length=0,
		)
		if hsn_short(g.gst_hsn_code)
	]


@frappe.whitelist(methods=["POST"])
def set_hsn(goods_items, gst_hsn_code) -> dict:
	"""Owner: change the code of one item or several. Invoices already made keep the one they
	carry."""
	permissions.require_role(permissions.GYM_OWNER)
	names = goods_items if isinstance(goods_items, list) else [goods_items]
	code = check_hsn(gst_hsn_code)
	for name in names:
		doc = get(name)
		doc.gst_hsn_code = code
		doc.save(ignore_permissions=True)
	return {"goods_items": names, "gst_hsn_code": code}


def provision(goods) -> str:
	"""Ensure the stock Item behind ``goods``, in step with its name, tax and rate."""
	company = _company_or_throw()
	setup = stock_setup.ensure(company)
	if goods.item and frappe.db.exists("Item", goods.item):
		item = frappe.get_doc("Item", goods.item)
	else:
		item = frappe.new_doc("Item")
		item.item_code = goods.name
		item.item_group = _resolve("Item Group", "Products", _ROOT_ITEM_GROUP)
		item.stock_uom = goods.unit
		item.is_stock_item = cint(goods.track_stock)
		item.valuation_method = "Moving Average"
		item.append(
			"item_defaults",
			{
				"company": company,
				"default_warehouse": setup.warehouse,
				"income_account": setup.income_account,
				"expense_account": setup.cost_account,
			},
		)
	item.item_name = goods.goods_name
	item.gst_hsn_code = check_hsn(goods.gst_hsn_code, goods.goods_name)
	template = item_tax_template(goods.gst_rate, company)
	item.set("taxes", [{"item_tax_template": template}] if template else [])
	item.flags.ignore_permissions = True
	item.save()
	if goods.item != item.name:
		goods.db_set("item", item.name, update_modified=False)
	return item.name


def on_goods_update(doc, method=None):
	"""``on_update`` for Goods Item. Not best-effort: goods without a stock item behind
	them can be neither bought nor sold, so the save fails with them."""
	if not frappe.flags.in_install:
		with billing._as_engine():
			provision(doc)


def get(name):
	if not name or not frappe.db.exists("Goods Item", name):
		frappe.throw(f"Item {name} not found.")
	return frappe.get_doc("Goods Item", name)


def merge_lines(items, price_field) -> list[frappe._dict]:
	"""``items`` from the app as ``{goods, qty, rate}``, one per item and price."""
	rows = frappe.parse_json(items) if isinstance(items, str) else items
	if not isinstance(rows, list) or not rows:
		frappe.throw("Add at least one item.")
	merged = {}
	for raw in rows:
		goods = get(raw.get("goods_item"))
		if not cint(goods.is_active):
			frappe.throw(f"{goods.goods_name} is inactive.")
		qty = flt(raw.get("qty"), 3)
		if qty <= 0:
			frappe.throw(f"{goods.goods_name}: enter a quantity greater than zero.")
		if cint(frappe.db.get_value("UOM", goods.unit, "must_be_whole_number")) and qty != int(qty):
			frappe.throw(f"{goods.goods_name}: the quantity must be a whole number.")
		rate = flt(raw.get(price_field), 2)
		if rate <= 0:
			frappe.throw(f"{goods.goods_name}: enter a price greater than zero.")
		line = merged.setdefault((goods.name, rate), frappe._dict(goods=goods, qty=0.0, rate=rate))
		line.qty += qty
	return list(merged.values())


def lock(names) -> None:
	"""Until this request ends nobody else can promise or deliver these goods. Always
	in name order, so two requests wanting the same pair can never wait on each other."""
	for name in sorted(set(names)):
		frappe.db.sql("SELECT name FROM `tabGoods Item` WHERE name = %s FOR UPDATE", name)


def levels(names=None, exclude_order=None, for_update=False) -> dict[str, frappe._dict]:
	"""``{goods: {on_hand, promised, free, value}}``.

	``for_update`` makes both reads locking ones, which see what another desk committed
	a moment ago whatever this request read earlier. ``exclude_order`` leaves out that
	order's own promise."""
	company = _company_or_throw()
	tail = "FOR UPDATE" if for_update else ""
	goods = frappe.get_all(
		"Goods Item",
		filters={"name": ["in", names]} if names else {},
		fields=["name", "item"],
		limit_page_length=0,
	)
	out = {g.name: frappe._dict(on_hand=0.0, promised=0.0, free=0.0, value=0.0) for g in goods}
	if not goods:
		return out
	by_item = {g.item: g.name for g in goods if g.item}
	params = {
		"items": tuple(by_item) or ("",),
		"goods": tuple(out),
		"warehouse": stock_setup._warehouse(company),
		"confirmed": CONFIRMED,
		"exclude": exclude_order or "",
	}
	for row in frappe.db.sql(
		f"""SELECT item_code, actual_qty, stock_value FROM `tabBin`
		WHERE warehouse = %(warehouse)s AND item_code IN %(items)s {tail}""",
		params,
		as_dict=True,
	):
		out[by_item[row.item_code]].update(on_hand=flt(row.actual_qty, 3), value=flt(row.stock_value, 2))
	for row in frappe.db.sql(
		f"""SELECT line.goods_item, line.qty
		FROM `tabCustomer Order Item` line
		INNER JOIN `tabCustomer Order` ord ON ord.name = line.parent
		WHERE ord.status = %(confirmed)s AND ord.name != %(exclude)s AND line.goods_item IN %(goods)s {tail}""",
		params,
		as_dict=True,
	):
		out[row.goods_item].promised += flt(row.qty)
	for row in out.values():
		row.free = flt(row.on_hand - row.promised, 3)
	return out


def assert_free(lines, exclude_order=None) -> None:
	"""Refuse, in plain words, to promise or hand over what is not free."""
	wanted: dict[str, float] = {}
	for line in lines:
		if cint(line.goods.track_stock):
			wanted[line.goods.name] = wanted.get(line.goods.name, 0.0) + line.qty
	if not wanted:
		return
	lock(wanted)
	stock = levels(list(wanted), exclude_order=exclude_order, for_update=True)
	for name, qty in wanted.items():
		have = stock[name]
		if qty > have.free + 0.0005:
			promised = (
				f" {have.promised:g} of the {have.on_hand:g} in stock are reserved for other orders."
				if have.promised
				else ""
			)
			frappe.throw(f"{name}: only {max(have.free, 0):g} available, {qty:g} required.{promised}")


@frappe.whitelist()
def list_goods() -> dict:
	"""Everything sold, with what is here, promised and free. Whoever sells does not see
	what it cost; what all of it is worth is for the owner and the accountant."""
	permissions.require_role(*permissions.SEES_STOCK)
	stock = levels()
	costs = permissions.has_role(*permissions.SEES_COST)
	rows = []
	for g in frappe.get_all(
		"Goods Item",
		filters={"is_active": 1},
		fields=[
			"name",
			"goods_name",
			"unit",
			"sell_price",
			"gst_rate",
			"gst_hsn_code",
			"track_stock",
			"photo",
		],
		order_by="goods_name asc",
		limit_page_length=0,
	):
		have = stock[g.name]
		row = {**g, "on_hand": have.on_hand, "promised": have.promised, "free": have.free}
		if costs:
			row["value"] = have.value
			row["average_cost"] = flt(have.value / have.on_hand, 2) if have.on_hand else 0.0
		rows.append(row)
	out = {"goods": rows, "is_owner": is_owner()}
	if permissions.has_role(*permissions.SEES_PROFIT):
		from netgainz.net_gainz.operations import purchases

		out["stock_value"] = flt(sum(r["value"] for r in rows), 2)
		out["owed_to_suppliers"] = purchases.owed()
	return out


@frappe.whitelist(methods=["POST"])
def save_goods(
	goods_name,
	sell_price=0,
	gst_rate=0,
	gst_hsn_code=None,
	unit="Nos",
	track_stock=1,
	count=None,
	unit_cost=None,
	photo=None,
) -> dict:
	"""Add something to sell. ``count``, how many are already on the shelf, is the owner's."""
	permissions.require_role(*permissions.BUYERS)
	if gst_rate and flt(gst_rate) not in billable_tax_rates(_company_or_throw()):
		frappe.throw(f"A GST rate of {flt(gst_rate):g}% is not set up for this business.")
	gst_hsn_code = check_hsn(gst_hsn_code)
	if frappe.db.exists("Goods Item", (goods_name or "").strip()):
		frappe.throw(f"{goods_name} already exists. Select it from the list.")
	doc = frappe.new_doc("Goods Item")
	doc.update(
		{
			"goods_name": goods_name,
			"sell_price": flt(sell_price),
			"gst_rate": flt(gst_rate),
			"gst_hsn_code": gst_hsn_code,
			"unit": unit,
			"track_stock": cint(track_stock),
		}
	)
	save_point = "save_goods"
	frappe.db.savepoint(save_point)
	try:
		doc.insert(ignore_permissions=True)
		if photo:
			set_photo(doc.name, photo)
		if flt(count) > 0:
			set_count(doc.name, count, unit_cost)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def set_count(goods_item, count, unit_cost=None) -> dict:
	"""Owner: "I counted, and there are this many." What was on the shelf before the app
	comes in as opening stock; after that the difference is a loss or a find."""
	from netgainz.net_gainz.accounting import branch

	permissions.require_role(permissions.GYM_OWNER)
	company = _company_or_throw()
	goods = get(goods_item)
	if not cint(goods.track_stock):
		frappe.throw(f"{goods.goods_name} is not tracked in stock.")
	count = flt(count, 3)
	if count < 0:
		frappe.throw("The stock count cannot be negative.")
	if cint(frappe.db.get_value("UOM", goods.unit, "must_be_whole_number")) and count != int(count):
		frappe.throw("The stock count must be a whole number.")
	lock([goods.name])
	setup = stock_setup.ensure(company)
	have = levels([goods.name], for_update=True)[goods.name]
	if count == have.on_hand:
		return {"name": goods.name, "on_hand": count}
	last = frappe.get_all(
		"Stock Ledger Entry",
		filters={"item_code": goods.item, "warehouse": setup.warehouse, "is_cancelled": 0},
		fields=["valuation_rate"],
		order_by="posting_datetime desc, creation desc",
		limit_page_length=1,
	)
	cost = flt(unit_cost, 2) or (flt(have.value / have.on_hand, 2) if have.on_hand else 0.0)
	cost = cost or (flt(last[0].valuation_rate) if last else 0.0)
	if cost <= 0 and count > 0:
		frappe.throw("Enter the cost price. It is needed to calculate profit.")
	opening = frappe.db.get_value("Account", {"company": company, "account_type": "Temporary", "is_group": 0})
	with billing._as_engine():
		doc = frappe.new_doc("Stock Reconciliation")
		doc.update(
			{
				"company": company,
				"purpose": "Stock Reconciliation" if last or not opening else "Opening Stock",
				"expense_account": opening
				if opening and not last
				else frappe.db.get_value("Company", company, "stock_adjustment_account")
				or setup.cost_account,
				"cost_center": branch.branch_cost_center(None, company),
				"items": [
					{
						"item_code": goods.item,
						"warehouse": setup.warehouse,
						"qty": count,
						"valuation_rate": cost,
					}
				],
			}
		)
		doc.insert()
		doc.submit()
	return {"name": goods.name, "on_hand": levels([goods.name])[goods.name].on_hand}


@frappe.whitelist(methods=["POST"])
def set_photo(goods_item, photo=None) -> dict:
	"""The picture staff pick this item by. Without ``photo`` it is taken off."""
	permissions.require_role(*permissions.BUYERS)
	doc = get(goods_item)
	if photo:
		url = photos.save("Goods Item", doc.name, "photo", photo, 720)
	else:
		photos.clear_old("Goods Item", doc.name, "photo")
		url = None
	doc.db_set("photo", url)
	return {"name": doc.name, "photo": url}


@frappe.whitelist()
def photo(goods_item):
	"""The picture itself, for a signed-in screen."""
	permissions.require_role(*permissions.SEES_STOCK)
	content = photos.read(frappe.db.get_value("Goods Item", goods_item, "photo"))
	if not content:
		raise frappe.DoesNotExistError
	frappe.local.response.update(
		{
			"type": "download",
			"filename": "photo.jpg",
			"filecontent": content,
			"content_type": "image/jpeg",
			"display_content_as": "inline",
		}
	)


@frappe.whitelist(methods=["POST"])
def set_price(goods_item, sell_price) -> dict:
	"""Owner: what one sells for, before GST. Bills already made keep their price."""
	permissions.require_role(permissions.GYM_OWNER)
	doc = get(goods_item)
	if flt(sell_price) <= 0:
		frappe.throw("Enter a selling price greater than zero.")
	doc.sell_price = flt(sell_price, 2)
	doc.save(ignore_permissions=True)
	return {"name": doc.name, "sell_price": doc.sell_price}
