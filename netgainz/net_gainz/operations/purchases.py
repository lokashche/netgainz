# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Supplier bills. A bill puts goods into stock at cost, books the GST as credit, and
leaves the total owed to the supplier. Nothing here is an Expense: stock becomes a
cost only when it is sold."""

import frappe
from frappe.utils import add_days, cint, date_diff, flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, currency, payment_modes, period_lock, stock_setup
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.doctype.shop_product.shop_product import item_tax_template
from netgainz.net_gainz.operations import goods, payments
from netgainz.net_gainz.operations.bookings import EPSILON, _company_or_throw
from netgainz.net_gainz.operations.once import once

# What a small supplier's bill usually says, and the longest the MSME rules allow.
TERMS_DAYS = 45
SHOWN = 100


def owed() -> float:
	"""Everything still owed on supplier bills."""
	row = frappe.db.sql(
		"SELECT SUM(outstanding_amount) FROM `tabPurchase Invoice` WHERE docstatus = 1 AND company = %s",
		_company_or_throw(),
	)
	return flt(row[0][0], 2) if row else 0.0


def tax_template(company, party_gstin, side) -> str | None:
	"""The GST template for one side, "Input" or "Output": central + state inside the
	state, integrated outside. ``party_gstin`` may be the state's number alone; with nothing
	known a customer is billed in-state."""
	home = frappe.db.get_value("Company", company, "gstin") or ""
	if not home or (side == "Input" and not party_gstin):
		return None
	place = "In-state" if home[:2] == (party_gstin or home)[:2] else "Out-state"
	doctype = "Purchase" if side == "Input" else "Sales"
	return frappe.db.get_value(
		f"{doctype} Taxes and Charges Template", {"company": company, "title": f"{side} GST {place}"}
	)


def company_address(company) -> str | None:
	"""The business's own address, which a GST bill must name."""
	from frappe.contacts.doctype.address.address import get_default_address

	address = get_default_address("Company", company)
	if not address and frappe.db.get_value("Company", company, "gstin"):
		frappe.throw("Enter your business address in Invoice settings. It is required on a GST invoice.")
	return address


@frappe.whitelist()
def list_suppliers() -> list[dict]:
	permissions.require_role(*permissions.SEES_PURCHASES)
	from netgainz.net_gainz.operations.bills import last_used

	last = last_used("Purchase Invoice", "supplier")
	rows = frappe.get_all(
		"Supplier",
		filters={"disabled": 0},
		fields=["name", "supplier_name", "gstin", "mobile_no"],
		order_by="supplier_name asc",
		limit_page_length=0,
	)
	for s in rows:
		s.last = last.get(s.name)
	return rows


def _supplier(name, gstin=None) -> str:
	"""The supplier called ``name``, made if new, with the GST number on their bill."""
	from india_compliance.gst_india.constants import STATE_NUMBERS

	gstin = (gstin or "").replace(" ", "").upper()
	if gstin and (len(gstin) != 15 or gstin[:2] not in STATE_NUMBERS.values()):
		frappe.throw("Invalid GSTIN. It must have 15 characters and start with the state code.")
	found = frappe.db.get_value("Supplier", {"supplier_name": name, "disabled": 0})
	doc = frappe.get_doc("Supplier", found) if found else frappe.new_doc("Supplier")
	if found and (not gstin or gstin == doc.gstin):
		return found
	if not found:
		doc.supplier_name = name
		doc.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0})
		# Without a GSTIN the country decides: any other makes them Overseas, and their bill is refused.
		doc.country = "India"
	if gstin:
		doc.update({"gstin": gstin, "gst_category": "Registered Regular"})
	with billing._as_engine():
		doc.save()
	return doc.name


def _with_new_goods(items, new_items) -> list:
	"""``items`` with every name in the list of goods, adding the ones that were not."""
	rows = frappe.parse_json(items) if isinstance(items, str) else items
	shared = frappe.parse_json(new_items) if isinstance(new_items, str) else new_items or {}
	out, rates = [], {}
	for raw in rows if isinstance(rows, list) else []:
		name = " ".join((raw.get("goods_item") or "").split())
		if not name:
			frappe.throw("Enter an item name on every line.")
		rate = flt(raw.get("unit_cost"), 2)
		if rates.setdefault(name.lower(), rate) != rate:
			# One name is one cost: averaged, the profit on each would be wrong.
			frappe.throw(f"{name} is on this bill at two cost prices. Use a separate item name for each.")
		known = frappe.db.exists("Goods Item", name)
		if not known:
			known = goods.save_goods(
				name,
				sell_price=flt(raw.get("sell_price")),
				track_stock=0 if cint(raw.get("not_for_sale")) else 1,
				gst_rate=shared.get("gst_rate"),
				gst_hsn_code=shared.get("gst_hsn_code"),
				unit=shared.get("unit") or "Nos",
			)["name"]
		if raw.get("photo"):
			goods.set_photo(known, raw["photo"])
		out.append({**raw, "goods_item": known})
	return out


@frappe.whitelist(methods=["POST"])
@once
def add_bill(
	supplier,
	items,
	bill_no,
	bill_date=None,
	supplier_gstin=None,
	new_items=None,
	due_date=None,
) -> dict:
	"""A supplier's bill arrived with the goods. ``items`` is ``[{goods_item,
	qty, unit_cost}]``; the cost is before GST, as a supplier's bill prints it.

	A supplier or an item not known yet is added on the way, so the bill is typed once.
	``new_items`` is what those items share: ``{gst_rate, gst_hsn_code, unit}``. A row
	may carry ``sell_price``, ``not_for_sale`` for packing and the like, and a ``photo``."""
	permissions.require_role(*permissions.BUYERS)
	company = _company_or_throw()
	currency.assert_paise_safe(company)
	day = getdate(today())
	period_lock.assert_postable(day, company)
	supplier = (supplier or "").strip()
	if not supplier:
		frappe.throw("Select a supplier.")
	billed_on = getdate(bill_date or day)
	if billed_on > day:
		frappe.throw("The bill date cannot be in the future.")
	due = max(getdate(due_date or add_days(billed_on, TERMS_DAYS)), day)
	bill_no = (bill_no or "").strip()
	if not bill_no:
		frappe.throw("Enter the bill number.")
	known = frappe.db.get_value("Supplier", {"supplier_name": supplier, "disabled": 0})
	if known and frappe.db.exists(
		"Purchase Invoice", {"supplier": known, "bill_no": bill_no, "docstatus": 1}
	):
		frappe.throw(f"Bill {bill_no} from {supplier} has already been entered.")

	save_point = "supplier_bill"
	frappe.db.savepoint(save_point)
	try:
		supplier = _supplier(supplier, supplier_gstin)
		lines = goods.merge_lines(_with_new_goods(items, new_items), "unit_cost")
		goods.lock([line.goods.name for line in lines])
		with billing._as_engine():
			setup = stock_setup.ensure(company)
			cost_center = branch.branch_cost_center(None, company)
			pi = frappe.new_doc("Purchase Invoice")
			pi.update(
				{
					"supplier": supplier,
					"company": company,
					"set_posting_time": 1,
					"posting_date": day,
					"due_date": due,
					"bill_no": bill_no,
					"bill_date": billed_on,
					"update_stock": 1,
					"set_warehouse": setup.warehouse,
					"cost_center": cost_center,
					"disable_rounded_total": 1,
				}
			)
			for line in lines:
				pi.append(
					"items",
					{
						"item_code": line.goods.item,
						"qty": line.qty,
						"rate": line.rate,
						"warehouse": setup.warehouse,
						"cost_center": cost_center,
					},
				)
			pi.billing_address = company_address(company)
			pi.set_missing_values(for_validate=True)
			currency.pin_to_company_currency(pi, company)
			template = tax_template(company, frappe.db.get_value("Supplier", supplier, "gstin"), "Input")
			if template:
				pi.taxes_and_charges = template
				pi.set("taxes", [])
				pi.set_taxes()
			for row, line in zip(pi.items, lines, strict=True):
				row.rate = line.rate
				row.item_tax_template = item_tax_template(line.goods.gst_rate, company) if template else None
			pi.insert()
			pi.submit()
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {
		"bill": pi.name,
		"goods_cost": flt(pi.net_total, 2),
		"gst": flt(pi.grand_total - pi.net_total, 2),
		"total": flt(pi.grand_total, 2),
		"owed": flt(pi.outstanding_amount, 2),
	}


# --------------------------------------------------------------------------- #
# what is owed, and paying it
# --------------------------------------------------------------------------- #
def bills_from(supplier=None, cancelled=False) -> list[frappe._dict]:
	"""Supplier bills, newest first. The date is the one printed on the bill."""
	filters = {
		"docstatus": ["in", [1, 2] if cancelled else [1]],
		"company": _company_or_throw(),
		"is_return": 0,
	}
	if supplier:
		filters["supplier"] = supplier
	return frappe.get_all(
		"Purchase Invoice",
		filters=filters,
		fields=[
			"name",
			"supplier",
			"supplier_name",
			"bill_no",
			"bill_date",
			"due_date",
			"grand_total",
			"outstanding_amount",
			"docstatus",
			"is_opening",
		],
		order_by="bill_date desc, creation desc",
		limit_page_length=0,
	)


def line(b) -> dict:
	cancelled = b.docstatus == 2
	return {
		"name": b.name,
		"supplier": b.supplier,
		"supplier_name": b.supplier_name,
		"bill_no": b.bill_no,
		"date": str(b.bill_date),
		"due_date": str(b.due_date),
		"days_left": date_diff(b.due_date, today()),
		"total": flt(b.grand_total, 2),
		"balance": 0.0 if cancelled else flt(b.outstanding_amount, 2),
		"cancelled": cancelled,
		"opening": b.is_opening == "Yes",
	}


def _spent() -> list:
	"""Expenses that name who was paid, newest first. Gyms and turfs buy this way."""
	return frappe.get_all(
		"Expense",
		filters=branch_mod.filter_by_branch(
			{"docstatus": 1, "vendor": ["is", "set"]}, branch_mod.scope(None)
		),
		fields=["name", "date", "category", "amount", "vendor"],
		order_by="date desc, creation desc",
		limit_page_length=0,
	)


def _same(typed, name) -> bool:
	return " ".join((typed or "").split()).lower() == name.lower()


@frappe.whitelist()
def overview() -> dict:
	"""What is owed, to whom, by when, and the bills behind it."""
	permissions.require_role(*permissions.SEES_PURCHASES)
	bills = [line(b) for b in bills_from(cancelled=True)]
	spent = _spent()
	suppliers: dict[str, dict] = {}
	for known in list_suppliers():
		suppliers[known.name] = {
			"name": known.name,
			"supplier_name": known.supplier_name,
			"phone": known.mobile_no,
			"spent": flt(sum(flt(e.amount) for e in spent if _same(e.vendor, known.supplier_name)), 2),
			"owed": 0.0,
			"bills": 0,
			"due_date": None,
		}
	for b in bills:
		s = suppliers.setdefault(
			b["supplier"],
			{
				"name": b["supplier"],
				"supplier_name": b["supplier_name"],
				"owed": 0.0,
				"bills": 0,
				"due_date": None,
			},
		)
		s["bills"] += not b["cancelled"]
		if b["balance"] > EPSILON:
			s["owed"] = flt(s["owed"] + b["balance"], 2)
			s["due_date"] = min(filter(None, (s["due_date"], b["due_date"])))
	return {
		"owed": flt(sum(b["balance"] for b in bills), 2),
		"suppliers": sorted(suppliers.values(), key=lambda s: (s["due_date"] or "9999", s["supplier_name"])),
		"bills": [b for i, b in enumerate(bills) if i < SHOWN or b["balance"] > EPSILON],
	}


@frappe.whitelist()
def get_bill(bill) -> dict:
	"""One supplier bill, its lines and what has been paid on it."""
	permissions.require_role(*permissions.SEES_PURCHASES)
	if not bill or not frappe.db.exists("Purchase Invoice", {"name": bill, "docstatus": ["in", [1, 2]]}):
		frappe.throw("Purchase bill not found.")
	doc = frappe.get_doc("Purchase Invoice", bill)
	return {
		**line(doc),
		"goods_cost": flt(doc.net_total, 2),
		"gst": flt(doc.grand_total - doc.net_total, 2),
		"items": [
			{
				"item": r.item_name,
				**(
					frappe.db.get_value(
						"Goods Item", {"item": r.item_code}, ["name as goods_item", "photo"], as_dict=True
					)
					or {}
				),
				"qty": r.qty,
				"unit": r.uom,
				"rate": r.rate,
				"amount": r.amount,
			}
			for r in doc.items
		],
		"payments": payments.made_on("Purchase Invoice", doc.name),
		"cancel_reason": (doc.remarks or "").removeprefix(payments.CANCELLED) if doc.docstatus == 2 else None,
	}


@frappe.whitelist()
def supplier(name) -> dict:
	"""One supplier, what is owed to them, and their bills."""
	permissions.require_role(*permissions.SEES_PURCHASES)
	from netgainz.net_gainz.operations import opening
	from netgainz.net_gainz.operations.parties import address_of

	doc = frappe.db.get_value("Supplier", name, ["name", "supplier_name", "gstin", "mobile_no"], as_dict=True)
	if not doc:
		frappe.throw("Supplier not found.")
	bills = [line(b) for b in bills_from(name, cancelled=True)]
	return {
		**doc,
		"address": address_of("Supplier", name),
		"owed": flt(sum(b["balance"] for b in bills), 2),
		"bills": bills,
		"adds_opening": opening.offered(),
		"expenses": [
			{"name": e.name, "date": str(e.date), "category": e.category, "amount": flt(e.amount, 2)}
			for e in _spent()
			if _same(e.vendor, doc.supplier_name)
		],
	}


@frappe.whitelist(methods=["POST"])
@once
def pay(supplier, amount, payment_mode="Bank Transfer", bill=None, paid_on=None, reference=None) -> dict:
	"""Owner: money paid to a supplier, against one ``bill`` or the ones due first.

	It settles a debt already in the books. It is never an Expense: the goods become a
	cost when they are sold, and counting the payment too would count them twice."""
	permissions.require_role(permissions.GYM_OWNER)
	company = _company_or_throw()
	currency.assert_paise_safe(company)
	paid_on = payments.paid_day(paid_on, company)
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("Enter an amount greater than zero.")
	if payment_mode not in payment_modes.PAYMENT_MODES:
		frappe.throw(f"{payment_mode} is not an accepted payment mode.")
	rows = frappe.db.sql(
		"""SELECT name, outstanding_amount, cost_center FROM `tabPurchase Invoice`
		WHERE docstatus = 1 AND company = %(company)s AND supplier = %(supplier)s
			AND outstanding_amount > 0 AND (%(bill)s IS NULL OR name = %(bill)s)
		ORDER BY due_date, bill_date, creation FOR UPDATE""",
		{"company": company, "supplier": supplier, "bill": bill or None},
		as_dict=True,
	)
	owed_now = flt(sum(flt(r.outstanding_amount) for r in rows), 2)
	if amount > owed_now + EPSILON:
		payments.too_much(owed_now)
	save_point = "pay_supplier"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			for row in rows:
				part = min(amount, flt(row.outstanding_amount, 2))
				if part <= 0:
					break
				_pay_bill(row, part, payment_mode, company, paid_on, payments.reference_of(reference))
				amount = flt(amount - part, 2)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"owed": flt(sum(flt(b.outstanding_amount) for b in bills_from(supplier)), 2)}


def _pay_bill(row, amount, payment_mode, company, paid_on, reference) -> None:
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	pe = get_payment_entry("Purchase Invoice", row.name)
	pe.posting_date = pe.reference_date = paid_on
	pe.mode_of_payment = payment_mode
	# Money leaves this account; ``paid_to`` stays the supplier's own.
	pe.paid_from = payment_modes.paid_to_account(company, payment_mode) or pe.paid_from
	pe.paid_amount = pe.received_amount = amount
	pe.cost_center = row.cost_center or branch.branch_cost_center(None, company)
	pe.reference_no = reference
	if not reference and frappe.db.get_value("Account", pe.paid_from, "account_type") == "Bank":
		pe.reference_no = row.name
	for ref in pe.references:
		ref.allocated_amount = amount if ref.reference_name == row.name else 0
	pe.insert()
	pe.submit()


# --------------------------------------------------------------------------- #
# a bill entered by mistake
# --------------------------------------------------------------------------- #
SOLD = "Items from this bill were already sold, so it cannot be cancelled."


def _enough_without(bill, items) -> bool:
	"""Whether every past movement of these items could have happened without ``bill``."""
	balance: dict[tuple, float] = {}
	for move in frappe.get_all(
		"Stock Ledger Entry",
		filters={"item_code": ["in", items or [""]], "is_cancelled": 0, "voucher_no": ["!=", bill]},
		fields=["item_code", "warehouse", "voucher_type", "actual_qty", "qty_after_transaction"],
		order_by="posting_datetime asc, creation asc",
		limit_page_length=0,
	):
		key = (move.item_code, move.warehouse)
		if move.voucher_type == "Stock Reconciliation":
			# A count says how many there are, whatever came before it.
			balance[key] = flt(move.qty_after_transaction)
		else:
			balance[key] = balance.get(key, 0.0) + flt(move.actual_qty)
		if balance[key] < -0.0005:
			return False
	return True


@frappe.whitelist(methods=["POST"])
@once
def cancel_bill(bill, reason=None) -> dict:
	"""Owner: take a supplier bill out of stock and out of the books. Its number can then
	be entered again. Refused once it is paid, or once its items are sold or reserved."""
	from erpnext.stock.stock_ledger import NegativeStockError

	permissions.require_role(permissions.GYM_OWNER)
	reason = payments.reason_of(reason, "cancelling this bill")
	company = _company_or_throw()
	if not bill or not frappe.db.exists(
		"Purchase Invoice", {"name": bill, "company": company, "is_return": 0}
	):
		frappe.throw("Purchase bill not found.")
	items = frappe.get_all(
		"Purchase Invoice Item", filters={"parent": bill}, fields=["item_code", "qty"], limit_page_length=0
	)
	names = dict(
		frappe.get_all(
			"Goods Item",
			filters={"item": ["in", [r.item_code for r in items]], "track_stock": 1},
			fields=["item", "name"],
			as_list=True,
		)
	)
	goods.lock(names.values())
	doc = frappe.get_doc("Purchase Invoice", bill, for_update=True)
	if doc.docstatus != 1:
		frappe.throw("This bill has already been cancelled.")
	if any(not p["reversed"] for p in payments.made_on("Purchase Invoice", bill)):
		frappe.throw("A payment is recorded on this bill. Reverse the payment, then cancel the bill.")
	if flt(doc.outstanding_amount, 2) != flt(doc.grand_total, 2):
		frappe.throw("Part of this bill has been settled, so it cannot be cancelled.")
	period_lock.assert_postable(doc.posting_date, company)
	stock = goods.levels(list(names.values()), for_update=True) if names else {}
	wanted: dict[str, float] = {}
	for row in items:
		if row.item_code in names:
			wanted[names[row.item_code]] = wanted.get(names[row.item_code], 0.0) + flt(row.qty)
	for name, qty in wanted.items():
		if stock[name].free < qty - 0.0005:
			frappe.throw(
				f"{name}: {qty:g} on this bill, only {stock[name].free:g} available. "
				"A bill cannot be cancelled after its items are sold or reserved."
			)
	if not _enough_without(bill, [r.item_code for r in items if r.item_code in names]):
		frappe.throw(SOLD)
	messages = len(frappe.local.message_log)
	save_point = "cancel_supplier_bill"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			doc.cancel()
		payments.keep_reason(doc, payments.CANCELLED, reason)
	except NegativeStockError:
		frappe.db.rollback(save_point=save_point)
		del frappe.local.message_log[messages:]
		frappe.throw(SOLD)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	if not frappe.flags.in_test:
		# Later sales of the same items were costed with this bill in the average.
		frappe.enqueue(
			"erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.repost_entries",
			queue="long",
			enqueue_after_commit=True,
		)
	return {"cancelled": doc.name}
