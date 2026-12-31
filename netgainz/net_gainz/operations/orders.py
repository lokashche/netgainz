# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Customer orders: promise, advance, deliver, and what the order earned.

* **Confirmed** promises the goods. Behind it is a submitted Sales Order, and an
  advance is a Payment Entry against that order: the customer's money, not income.
* **Delivered** raises the Sales Invoice, takes the goods out of stock, and sets this
  order's own advance against it (never the customer's other money). Income and the
  cost of those goods land in the books together.
* **What it earned** = invoice before GST, less what the goods cost in the stock
  ledger, less the expenses recorded on the order.

Every action locks the order and re-reads its status first, so a double tap cannot
invoice twice; then the goods, so two desks cannot promise the same pieces.
"""

import frappe
from frappe.utils import flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, currency, payment_modes, period_lock, stock_setup
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting.provisioning import DEFAULT_CUSTOMER_TYPE, _resolve
from netgainz.net_gainz.doctype.customer_order.customer_order import CANCELLED, CONFIRMED, DELIVERED
from netgainz.net_gainz.doctype.shop_product.shop_product import item_tax_template
from netgainz.net_gainz.operations import goods, payments, purchases
from netgainz.net_gainz.operations.bookings import EPSILON, _company_or_throw, _payment_mode
from netgainz.net_gainz.operations.once import once

DELIVERY_CATEGORY = "Delivery and transport"
WALK_IN = "Walk-in Customer"


def _ready() -> str:
	permissions.require_role(*permissions.SELLERS)
	company = _company_or_throw()
	currency.assert_paise_safe(company)
	period_lock.assert_postable(getdate(today()), company)
	return company


def _customer(name, phone=None, gstin=None, address=None) -> str:
	"""The customer called ``name``, made if new, with any GST details given kept on them."""
	found = frappe.db.get_value("Customer", {"customer_name": name, "disabled": 0})
	if gstin and name == WALK_IN:
		# It would stay on the one record every walk-in shares.
		frappe.throw("Enter the customer's name. It is required on an invoice with a GSTIN.")
	if found:
		if phone and not frappe.db.get_value("Customer", found, "mobile_no"):
			frappe.db.set_value("Customer", found, "mobile_no", phone, update_modified=False)
		if gstin and gstin != frappe.db.get_value("Customer", found, "gstin"):
			_set_gstin(found, gstin, address)
		return found
	doc = frappe.new_doc("Customer")
	doc.customer_name = name
	doc.customer_type = DEFAULT_CUSTOMER_TYPE
	doc.customer_group = _resolve("Customer Group", "Individual", None)
	doc.territory = _resolve("Territory", "All Territories", None)
	doc.insert()
	if phone:
		doc.db_set("mobile_no", phone, update_modified=False)
	if gstin:
		_set_gstin(doc.name, gstin, address)
	return doc.name


def _set_gstin(customer, gstin, address) -> None:
	"""A registered buyer. The invoice must carry their address, in their GST state."""
	from india_compliance.gst_india.constants import STATE_NUMBERS

	address = frappe.parse_json(address) if isinstance(address, str) else address or {}
	line, city, pincode = ((address.get(k) or "").strip() for k in ("line", "city", "pincode"))
	state = next((name for name, number in STATE_NUMBERS.items() if number == gstin[:2]), None)
	if len(gstin) != 15 or not state:
		frappe.throw("Invalid GSTIN. It must have 15 characters and start with the state code.")
	if not (line and city and pincode):
		frappe.throw(
			"Enter the customer's address, city and PIN code. They are required on an invoice with a GSTIN."
		)
	_check_pincode(pincode, state)
	doc = frappe.get_doc("Customer", customer)
	doc.update({"gstin": gstin, "gst_category": "Registered Regular"})
	doc.save()
	save_address(doc, line, city, pincode, state)


def save_address(party, line, city, pincode, state) -> None:
	"""The address the next bills carry. A changed one is a new record: bills already
	made keep pointing at the address they were made with."""
	field = f"{party.doctype.lower()}_primary_address"
	old = party.get(field)
	new = {
		"address_line1": line,
		"city": city,
		"state": state,
		"pincode": pincode,
		"gstin": party.gstin or None,
	}
	if old:
		now = frappe.db.get_value("Address", old, list(new), as_dict=True)
		if all((now[k] or None) == v for k, v in new.items()):
			return
		retire_address(old)
	saved = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": party.get(f"{party.doctype.lower()}_name"),
			"address_type": "Billing",
			**new,
			"country": "India",
			"gst_category": "Registered Regular" if party.gstin else "Unregistered",
			"is_primary_address": 1,
			"links": [{"link_doctype": party.doctype, "link_name": party.name}],
		}
	).insert()
	party.db_set(field, saved.name, update_modified=False)


def retire_address(name) -> None:
	"""Kept for the bills that carry it, and never picked for a new one."""
	frappe.db.set_value("Address", name, {"is_primary_address": 0, "disabled": 1})


def _check_pincode(pincode, state) -> None:
	"""The rule India Compliance applies to an address, refused in the owner's words."""
	from india_compliance.gst_india.utils import validate_pincode

	try:
		validate_pincode(frappe._dict(country="India", pincode=pincode, state=state, name=""))
	except frappe.ValidationError:
		frappe.clear_last_message()
		frappe.throw(f"PIN code {pincode} is not in {state}, the state of the GSTIN. Check both.")


def _take(doctype, name, amount, payment_mode, cost_center, company, paid_on=None, reference=None) -> str:
	"""Take ``amount`` against an order (an advance) or its invoice (the balance)."""
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	pe = get_payment_entry(doctype, name)
	pe.posting_date = pe.reference_date = payments.paid_day(paid_on, company)
	pe.mode_of_payment = payment_mode
	pe.paid_to = payment_modes.paid_to_account(company, payment_mode) or pe.paid_to
	pe.paid_amount = pe.received_amount = amount
	pe.cost_center = cost_center
	pe.reference_no = payments.reference_of(reference)
	if not pe.reference_no and frappe.db.get_value("Account", pe.paid_to, "account_type") == "Bank":
		pe.reference_no = name
	billing._allocate_oldest_first(pe, name, amount)
	pe.insert()
	pe.submit()
	return pe.name


def _locked(name):
	"""The order, held until this request ends."""
	if not name or not frappe.db.sql("SELECT name FROM `tabCustomer Order` WHERE name = %s FOR UPDATE", name):
		frappe.throw("Order not found.")
	branch_mod.assert_can_see("Customer Order", name)
	return frappe.get_doc("Customer Order", name, for_update=True)


def _lines(items, discount) -> tuple[list, float]:
	"""What is sold, and the discount off its total, both checked."""
	lines = goods.merge_lines(items, "rate")
	for line in lines:
		goods.check_hsn(line.goods.gst_hsn_code, line.goods.goods_name)
	discount = flt(discount, 2)
	if discount < 0:
		frappe.throw("The discount cannot be negative.")
	if discount >= sum(line.qty * line.rate for line in lines):
		frappe.throw("The discount must be less than the subtotal.")
	return lines, discount


def _sales_order(company, customer, lines, discount, needed):
	"""The sale as the books hold it, not saved yet."""
	setup = stock_setup.ensure(company)
	cost_center = branch.branch_cost_center(branch.ensure_default_branch(company), company)
	so = frappe.new_doc("Sales Order")
	so.update(
		{
			"customer": customer,
			"company": company,
			"transaction_date": getdate(today()),
			"delivery_date": needed,
			"set_warehouse": setup.warehouse,
			"cost_center": cost_center,
			"disable_rounded_total": 1,
			"apply_discount_on": "Net Total",
			"discount_amount": discount,
		}
	)
	for line in lines:
		so.append(
			"items",
			{
				"item_code": line.goods.item,
				"qty": line.qty,
				"rate": line.rate,
				"delivery_date": needed,
				"warehouse": setup.warehouse,
				"cost_center": cost_center,
			},
		)
	so.company_address = purchases.company_address(company)
	so.set_missing_values(for_validate=True)
	currency.pin_to_company_currency(so, company)
	# Without a GSTIN, the address on the invoice says which state the goods are sold to.
	buyer = frappe.db.get_value("Customer", customer, "gstin") or (
		so.customer_address and frappe.db.get_value("Address", so.customer_address, "gst_state_number")
	)
	template = purchases.tax_template(company, buyer, "Output")
	if template:
		so.taxes_and_charges = template
		so.set("taxes", [])
		so.set_taxes()
	for row, line in zip(so.items, lines, strict=True):
		row.rate = line.rate
		row.item_tax_template = item_tax_template(line.goods.gst_rate, company)
	return so


@frappe.whitelist(methods=["POST"])
@once
def create_order(
	customer_name,
	items,
	promised_on=None,
	advance=0,
	payment_mode="Cash",
	phone=None,
	notes=None,
	gstin=None,
	address=None,
	discount=0,
	reference=None,
	source=None,
	counter_sale=False,
) -> dict:
	"""Confirm an order: promise the goods and take any advance, in one action.

	Rates are before GST, the way this trade writes them; ``discount`` comes off their
	total, and GST is worked out on what is left. ``source`` is the estimate or the draft
	it is made from; a ``counter_sale`` is invoiced in the same step."""
	from netgainz.net_gainz.operations import estimates

	company = _ready()
	customer_name = (customer_name or "").strip()
	if not customer_name:
		frappe.throw("Select a customer for this order.")
	needed = getdate(promised_on or today())
	if needed < getdate(today()):
		frappe.throw("The delivery date cannot be in the past.")
	gstin = (gstin or "").replace(" ", "").upper()
	phone = (phone or "").strip() or None
	advance = flt(advance, 2)
	if advance < 0:
		frappe.throw("The advance cannot be negative.")
	payment_mode = _payment_mode(payment_mode)
	lines, discount = _lines(items, discount)
	goods.assert_free(lines)

	save_point = "customer_order"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			so = _sales_order(
				company, _customer(customer_name, phone, gstin, address), lines, discount, needed
			)
			so.insert()
			so.submit()
			total = flt(so.grand_total, 2)
			if advance > total + EPSILON:
				frappe.throw(
					f"The advance (₹{payments.money(advance)}) cannot be more than the order total "
					f"(₹{payments.money(total)})."
				)
			if advance > 0:
				_take(
					"Sales Order",
					so.name,
					advance,
					payment_mode,
					so.cost_center,
					company,
					reference=reference,
				)
		order = frappe.get_doc(
			{
				"doctype": "Customer Order",
				"customer_name": customer_name,
				"customer": so.customer,
				"phone": phone,
				"order_date": getdate(today()),
				"promised_on": needed,
				"branch": branch.ensure_default_branch(company),
				"status": CONFIRMED,
				"grand_total": total,
				"sales_order": so.name,
				"notes": notes,
				"items": [
					{"goods_item": line.goods.name, "qty": line.qty, "rate": line.rate} for line in lines
				],
			}
		)
		order.flags.counter_sale = counter_sale
		order.insert(ignore_permissions=True)
		if source:
			estimates.used(source, order.name)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return get_order(order.name)


@frappe.whitelist(methods=["POST"])
@once
def change_order(order, items, discount=0, promised_on=None) -> dict:
	"""The customer changed something before delivery. The order keeps its number and the
	advance paid on it; ERPNext's own "Update Items" changes the entry behind it."""
	from erpnext.controllers.accounts_controller import update_child_qty_rate

	_ready()
	doc = _locked(order)
	_assert_pending(doc)
	lines, discount = _lines(items, discount)
	needed = getdate(promised_on or doc.promised_on or today())
	if needed < getdate(today()) and needed != getdate(doc.promised_on):
		frappe.throw("The delivery date cannot be in the past.")
	# What it held and what it will hold, together, in the order every sale locks them.
	goods.lock([*(row.goods_item for row in doc.items), *(line.goods.name for line in lines)])
	goods.assert_free(lines, exclude_order=doc.name)

	messages = len(frappe.local.message_log)
	save_point = "change_order"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			so = frappe.get_doc("Sales Order", doc.sales_order, for_update=True)
			have: dict[str, list] = {}
			for row in so.items:
				have.setdefault(row.item_code, []).append(row.name)
			rows = [
				{
					"docname": have[line.goods.item].pop(0) if have.get(line.goods.item) else None,
					"item_code": line.goods.item,
					"qty": line.qty,
					"rate": line.rate,
					"delivery_date": str(needed),
				}
				for line in lines
			]
			frappe.db.set_value(
				"Sales Order",
				so.name,
				{"discount_amount": discount, "delivery_date": needed},
				update_modified=False,
			)
			# India Compliance works the GST out again only when told an item changed; a new
			# discount changes it too.
			frappe.flags.through_update_item = True
			try:
				update_child_qty_rate("Sales Order", frappe.as_json(rows), so.name)
			finally:
				frappe.flags.through_update_item = False
			frappe.db.set_value(
				"Sales Order Item", {"parent": so.name}, "cost_center", so.cost_center, update_modified=False
			)
			total, paid = (
				flt(v, 2)
				for v in frappe.db.get_value("Sales Order", so.name, ["grand_total", "advance_paid"])
			)
		if paid > total + EPSILON:
			frappe.throw(
				f"The advance already received (₹{payments.money(paid)}) is more than the new total "
				f"(₹{payments.money(total)}). Cancel this order to refund the advance or keep it as "
				"credit, then create a new one."
			)
		doc.update({"promised_on": needed, "grand_total": total})
		doc.set(
			"items",
			[{"goods_item": line.goods.name, "qty": line.qty, "rate": line.rate} for line in lines],
		)
		doc.flags.by_order_action = True
		doc.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	del frappe.local.message_log[messages:]
	return get_order(doc.name)


def _assert_pending(doc) -> None:
	if doc.status == CANCELLED:
		frappe.throw("This order has been cancelled.")
	if doc.status != CONFIRMED:
		frappe.throw("This order has already been delivered.")


@frappe.whitelist(methods=["POST"])
@once
def cancel_order(order, reason=None, money="back", payment_mode="Cash", reference=None) -> dict:
	"""Owner: the customer called it off before delivery. Its items are free to sell again.
	The advance is given back by ``payment_mode``, or with ``money="keep"`` held for the
	customer's next invoice."""
	from erpnext.accounts.utils import unlink_ref_doc_from_payment_entries

	company = _ready()
	permissions.require_role(permissions.GYM_OWNER)
	doc = _locked(order)
	_assert_pending(doc)
	reason = payments.reason_of(reason, "cancelling this order")
	if money not in ("back", "keep"):
		frappe.throw("Select whether to refund the advance or keep it as credit.")
	payment_mode = _payment_mode(payment_mode)
	# In the order every sale takes them, so this waits for one in progress, not against it.
	goods.lock([row.goods_item for row in doc.items])
	advances = [p for p in payments.made_on("Sales Order", doc.sales_order) if not p.reversed]
	paid = flt(sum(flt(p.amount) for p in advances), 2)

	messages = len(frappe.local.message_log)
	save_point = "cancel_order"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			# The money stays in the books as the customer's own, no longer for this order.
			unlink_ref_doc_from_payment_entries(frappe.get_doc("Sales Order", doc.sales_order))
			frappe.get_doc("Sales Order", doc.sales_order).cancel()
			if money == "back":
				given = flt(
					sum(payments.refund(p.name, payment_mode, company, reference) for p in advances), 2
				)
				if given != paid:
					frappe.throw("The advance could not be refunded in the accounts. No changes were saved.")
		doc.update(
			{
				"status": CANCELLED,
				"cancelled_on": getdate(today()),
				"cancel_reason": reason,
				"advance_refunded": paid if money == "back" else 0,
				"advance_kept": paid if money == "keep" else 0,
			}
		)
		doc.flags.by_order_action = True
		doc.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	del frappe.local.message_log[messages:]
	return get_order(doc.name)


@frappe.whitelist(methods=["POST"])
def deliver(order, collect=0, payment_mode="Cash", reference=None) -> dict:
	"""Hand the goods over: invoice, stock out, advance used, and ``collect`` taken now."""
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

	company = _ready()
	doc = _locked(order)
	_assert_pending(doc)
	collect = flt(collect, 2)
	if collect < 0:
		frappe.throw("The amount received cannot be negative.")
	payment_mode = _payment_mode(payment_mode)
	lines = [frappe._dict(goods=goods.get(row.goods_item), qty=flt(row.qty)) for row in doc.items]
	goods.assert_free(lines, exclude_order=doc.name)

	save_point = "customer_order_deliver"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			setup = stock_setup.ensure(company)
			si = make_sales_invoice(doc.sales_order, ignore_permissions=True)
			# Where the business is today, which may have changed since the order was taken.
			si.company_address = purchases.company_address(company)
			si.set_posting_time = 1
			si.posting_date = si.due_date = getdate(today())
			si.set("payment_schedule", [])
			si.update_stock = 1
			si.set_warehouse = setup.warehouse
			si.disable_rounded_total = 1
			si.apply_discount_on = "Net Total"
			si.discount_amount = flt(frappe.db.get_value("Sales Order", doc.sales_order, "discount_amount"))
			# Only money given for THIS order; the customer may have others open.
			si.only_include_allocated_payments = 1
			si.allocate_advances_automatically = 0
			si.set_advances()
			goods.renew_hsn(si.items)
			si.insert()
			si.submit()
			balance = flt(frappe.db.get_value("Sales Invoice", si.name, "outstanding_amount"), 2)
			if collect > balance + EPSILON:
				payments.too_much(balance)
			if collect > 0:
				_take(
					"Sales Invoice",
					si.name,
					collect,
					payment_mode,
					si.cost_center,
					company,
					reference=reference,
				)
		doc.update({"status": DELIVERED, "sales_invoice": si.name, "delivered_on": getdate(today())})
		doc.flags.by_order_action = True
		doc.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return get_order(doc.name)


@frappe.whitelist(methods=["POST"])
@once
def add_cost(order, amount, note=None, payment_mode="Cash") -> dict:
	"""Owner: money spent on this order, such as the van that delivered it."""
	company = _ready()
	permissions.require_role(permissions.GYM_OWNER)
	doc = _locked(order)
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("Enter an amount greater than zero.")
	if payment_mode not in payment_modes.PAYMENT_MODES:
		frappe.throw(f"{payment_mode} is not an accepted payment mode.")
	if not frappe.db.exists("Expense Category", DELIVERY_CATEGORY):
		frappe.get_doc(
			{
				"doctype": "Expense Category",
				"category_name": DELIVERY_CATEGORY,
				"pf_bucket": "Pass-Through",
				"description": "Transport and delivery expenses for an order.",
			}
		).insert(ignore_permissions=True)
	stock_setup.ensure(company)
	expense = frappe.get_doc(
		{
			"doctype": "Expense",
			"date": getdate(today()),
			"category": DELIVERY_CATEGORY,
			"amount": amount,
			"payment_mode": payment_mode,
			"branch": doc.branch,
			"company": company,
			"customer_order": doc.name,
			"notes": (note or "").strip() or f"Delivery for {doc.customer_name}",
		}
	)
	expense.flags.ignore_permissions = True
	expense.insert()
	expense.submit()
	return get_order(doc.name)


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def _paid_and_balance(order) -> tuple[float, float]:
	from netgainz.net_gainz.operations import returns

	if order.status == CANCELLED:
		return 0.0, 0.0
	if order.sales_invoice:
		balance = flt(frappe.db.get_value("Sales Invoice", order.sales_invoice, "outstanding_amount"), 2)
		back = returns.returned_on([order.sales_invoice]).get(order.sales_invoice, 0.0)
		# What they paid and the shop has kept: not what went back with the goods.
		return max(0.0, flt(order.grand_total - back - balance, 2)), balance
	paid = flt(frappe.db.get_value("Sales Order", order.sales_order, "advance_paid"), 2)
	return paid, flt(order.grand_total - paid, 2)


def _earned(order) -> dict:
	"""Revenue, cost of the goods, expenses and what is left, all from the books."""
	from netgainz.net_gainz.operations import returns

	# The bill, and the credit notes that took part of it back.
	bills = [order.sales_invoice, *(n.name for n in returns.notes_on([order.sales_invoice]))]
	revenue = flt(
		sum(frappe.get_all("Sales Invoice", filters={"name": ["in", bills]}, pluck="base_net_total")), 2
	)
	cost = -flt(
		frappe.db.sql(
			"""SELECT SUM(stock_value_difference) FROM `tabStock Ledger Entry`
			WHERE voucher_type = 'Sales Invoice' AND voucher_no IN %s AND is_cancelled = 0""",
			(tuple(bills),),
		)[0][0],
		2,
	)
	expenses = frappe.get_all(
		"Expense",
		filters={"customer_order": order.name, "docstatus": ["<", 2]},
		fields=["name", "amount", "notes"],
		order_by="creation asc",
		limit_page_length=0,
	)
	spent = flt(sum(flt(e.amount) for e in expenses), 2)
	left = flt(revenue - cost - spent, 2)
	uncounted = frappe.get_all(
		"Goods Item",
		filters={"name": ["in", [r.goods_item for r in order.items]], "track_stock": 0},
		pluck="name",
	)
	return {
		"cost_unknown": uncounted,
		"revenue": revenue,
		"goods_cost": cost,
		"expenses": expenses,
		"expenses_total": spent,
		"left": left,
		"left_pct": flt(100 * left / revenue, 1) if revenue else 0.0,
	}


def _came_back(doc) -> dict:
	"""What was returned on a bill, line by line, and where the money for it went."""
	from netgainz.net_gainz.operations import returns

	si, pieces = doc.sales_invoice, returns.pieces_back(doc.sales_invoice)
	rows = frappe.get_all("Sales Invoice Item", filters={"parent": si}, fields=["*"], order_by="idx asc")
	notes = returns.notes_on([si])
	return {
		# Its name on the bill, how many came back, and what one is worth with GST.
		"lines": {
			r.idx: (
				r.name,
				pieces.get(r.name, 0.0),
				flt(r.net_amount + sum(flt(r.get(f"{t}_amount")) for t in ("cgst", "sgst", "igst"))) / r.qty,
			)
			for r in rows
		},
		"payments": [
			*payments.made_on("Sales Invoice", si, own=(doc.sales_order,)),
			*returns.credit_used_on(si),
		],
		"returned": flt(sum(n.amount for n in notes), 2),
		"cancelled": bool(notes) and all(flt(r.qty - pieces.get(r.name, 0.0), 3) <= 0 for r in rows),
		"notes": [
			{
				"name": n.name,
				"date": str(n.posting_date),
				"amount": n.amount,
				"given_back": returns.given_back(n.name),
				"held": n.held,
			}
			for n in notes
		],
		"credit": returns.credit_of(doc.customer),
	}


def _other(order) -> dict | None:
	"""The invoice on the other side of a correction."""
	return order and {
		"name": order,
		"bill_no": frappe.db.get_value("Customer Order", order, "sales_invoice"),
	}


@frappe.whitelist()
def get_order(order) -> dict:
	permissions.require_role(*permissions.SEES_SALES)
	if not frappe.db.exists("Customer Order", order):
		frappe.throw("Order not found.")
	branch_mod.assert_can_see("Customer Order", order)
	doc = frappe.get_doc("Customer Order", order)
	paid, balance = _paid_and_balance(doc)
	back = _came_back(doc) if doc.sales_invoice else {}
	books = frappe.db.get_value(
		"Sales Invoice" if doc.sales_invoice else "Sales Order",
		doc.sales_invoice or doc.sales_order,
		["net_total", "discount_amount", *(["earlier_number"] if doc.sales_invoice else [])],
		as_dict=True,
	)
	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"phone": doc.phone or frappe.db.get_value("Customer", doc.customer, "mobile_no"),
		"order_date": str(doc.order_date),
		"promised_on": str(doc.promised_on) if doc.promised_on else None,
		"delivered_on": str(doc.delivered_on) if doc.delivered_on else None,
		"status": doc.status,
		"bill_no": doc.sales_invoice,
		"earlier_number": books.get("earlier_number"),
		"items": [
			{
				"goods_item": r.goods_item,
				"photo": frappe.db.get_value("Goods Item", r.goods_item, "photo"),
				"line": back["lines"].get(r.idx, (None, 0.0))[0] if back else None,
				"returned": back["lines"].get(r.idx, (None, 0.0, 0.0))[1] if back else 0.0,
				"each": back["lines"].get(r.idx, (None, 0.0, 0.0))[2] if back else 0.0,
				"qty": r.qty,
				"unit": frappe.get_cached_value("Goods Item", r.goods_item, "unit"),
				"rate": r.rate,
				"amount": r.amount,
			}
			for r in doc.items
		],
		"total": flt(doc.grand_total),
		"discount": flt(books.discount_amount, 2),
		"gst": flt(doc.grand_total - books.net_total, 2),
		"paid": paid,
		"balance": balance,
		"payments": back["payments"] if back else payments.made_on("Sales Order", doc.sales_order),
		"returned": back["returned"] if back else 0.0,
		"cancelled": back["cancelled"] if back else doc.status == CANCELLED,
		"cancel_reason": doc.cancel_reason,
		"advance_refunded": flt(doc.advance_refunded, 2),
		"advance_kept": flt(doc.advance_kept, 2),
		"corrects": _other(doc.corrects),
		"corrected_by": _other(frappe.db.get_value("Customer Order", {"corrects": doc.name})),
		"notes": back["notes"] if back else [],
		"credit": back["credit"] if back else 0.0,
		"is_owner": goods.is_owner(),
		"earned": _earned(doc)
		if doc.sales_invoice and permissions.has_role(*permissions.SEES_PROFIT)
		else None,
	}


def _orders(status) -> list:
	return frappe.get_all(
		"Customer Order",
		filters=branch_mod.filter_by_branch({"status": status}, branch_mod.scope(None)),
		fields=[
			"name",
			"customer",
			"customer_name",
			"promised_on",
			"delivered_on",
			"status",
			"grand_total",
			"sales_order",
			"sales_invoice",
		],
		order_by="promised_on asc, creation desc" if status == CONFIRMED else "modified desc",
		limit_page_length=200,
	)


@frappe.whitelist()
def list_orders() -> dict:
	"""Open orders first, soonest needed at the top; then delivered, then cancelled."""
	permissions.require_role(*permissions.SEES_SALES)
	rows = []
	for status in (CONFIRMED, DELIVERED, CANCELLED):
		rows += _orders(status)
	lines: dict[str, list] = {}
	if rows:
		for r in frappe.get_all(
			"Customer Order Item",
			filters={"parent": ["in", [o.name for o in rows]]},
			fields=["parent", "goods_item", "qty"],
			order_by="idx asc",
			limit_page_length=0,
		):
			lines.setdefault(r.parent, []).append(f"{flt(r.qty):g} x {r.goods_item}")
	out = []
	for o in rows:
		paid, balance = _paid_and_balance(o)
		out.append(
			{
				"name": o.name,
				"customer": o.customer,
				"customer_name": o.customer_name,
				"promised_on": str(o.promised_on) if o.promised_on else None,
				"delivered_on": str(o.delivered_on) if o.delivered_on else None,
				"status": o.status,
				"total": flt(o.grand_total),
				"paid": paid,
				"balance": balance,
				"items_text": ", ".join(lines.get(o.name, [])),
			}
		)
	return {
		"orders": out,
		"to_deliver": sum(1 for o in out if o["status"] == CONFIRMED),
		"to_collect": flt(sum(o["balance"] for o in out), 2),
	}


@frappe.whitelist()
def list_customers() -> list[str]:
	permissions.require_role(*permissions.SEES_SALES)
	return frappe.get_all(
		"Customer",
		filters={"disabled": 0},
		pluck="customer_name",
		order_by="customer_name asc",
		limit_page_length=200,
	)
