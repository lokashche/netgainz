# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Goods that come back, and bills made by mistake.

A bill in the books is never erased. What comes back is a credit note against it: the
pieces return to stock at the cost they left with, the GST goes down with them, and the
bill keeps its number. Cancelling a bill is the same thing for everything still on it.

The credit clears what is unpaid on that bill first. Anything over is the customer's own
money: given back now, or held for their next bill.
"""

import frappe
from frappe.utils import cint, flt, getdate, nowtime, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, refunds
from netgainz.net_gainz.operations import orders, payments
from netgainz.net_gainz.operations.bookings import EPSILON, _net_off, _payment_mode
from netgainz.net_gainz.operations.once import once

# Several part returns each round their own GST, so together they can miss a bill by paise.
PAISE = 0.1
BACK, KEEP = "back", "keep"


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def notes_on(invoices) -> list[frappe._dict]:
	"""Every credit note against these bills, oldest first; ``amount`` is positive."""
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "is_return": 1, "return_against": ["in", invoices or [""]]},
		fields=["name", "posting_date", "return_against", "grand_total", "outstanding_amount"],
		order_by="posting_date asc, creation asc",
		limit_page_length=0,
	)
	for r in rows:
		r.amount = -flt(r.grand_total, 2)
		r.held = max(0.0, -flt(r.outstanding_amount, 2))
	return rows


def returned_on(invoices) -> dict[str, float]:
	"""``{bill: what came back on it}``"""
	out: dict[str, float] = {}
	for note in notes_on(invoices):
		out[note.return_against] = flt(out.get(note.return_against, 0.0) + note.amount, 2)
	return out


def pieces_back(sales_invoice) -> dict[str, float]:
	"""``{line of the bill: how many of it have come back}``"""
	return {
		r.line: flt(r.qty, 3)
		for r in frappe.db.sql(
			"""SELECT row_.sales_invoice_item AS line, -SUM(row_.qty) AS qty
			FROM `tabSales Invoice Item` row_ INNER JOIN `tabSales Invoice` note ON note.name = row_.parent
			WHERE note.docstatus = 1 AND note.is_return = 1 AND note.return_against = %s
			GROUP BY row_.sales_invoice_item""",
			sales_invoice,
			as_dict=True,
		)
	}


def given_back(note) -> float:
	"""Money handed back on one credit note."""
	return -flt(
		frappe.db.sql(
			"""SELECT SUM(ref.allocated_amount) FROM `tabPayment Entry Reference` ref
			INNER JOIN `tabPayment Entry` pe ON pe.name = ref.parent
			WHERE pe.docstatus = 1 AND pe.payment_type = 'Pay' AND ref.reference_name = %s""",
			note,
		)[0][0],
		2,
	)


def kept_on(note) -> float:
	"""What a credit note left with the shop for later bills, used by now or not."""
	used = frappe.db.sql(
		"""SELECT SUM(other.debit_in_account_currency) FROM `tabJournal Entry Account` other
		INNER JOIN `tabJournal Entry` je ON je.name = other.parent
		INNER JOIN `tabJournal Entry Account` bill
			ON bill.parent = other.parent AND bill.credit_in_account_currency > 0
		INNER JOIN `tabSales Invoice` cn ON cn.name = other.reference_name
		WHERE je.docstatus = 1 AND cn.name = %s AND other.debit_in_account_currency > 0
			AND bill.reference_name != cn.return_against""",
		note,
	)[0][0]
	return flt(flt(used) - flt(frappe.db.get_value("Sales Invoice", note, "outstanding_amount")), 2)


def credit_used_on(sales_invoice) -> list[dict]:
	"""Credit from the customer's other bills that was set against this one."""
	return frappe.db.sql(
		"""SELECT je.posting_date AS date, 'Customer credit' AS mode, bill.credit_in_account_currency AS amount
		FROM `tabJournal Entry Account` bill
		INNER JOIN `tabJournal Entry` je ON je.name = bill.parent
		INNER JOIN `tabJournal Entry Account` other
			ON other.parent = bill.parent AND other.debit_in_account_currency > 0
		INNER JOIN `tabSales Invoice` note ON note.name = other.reference_name
		WHERE je.docstatus = 1 AND bill.reference_name = %(bill)s AND bill.credit_in_account_currency > 0
			AND note.is_return = 1 AND note.return_against != %(bill)s
		ORDER BY je.creation""",
		{"bill": sales_invoice},
		as_dict=True,
	)


def _held_notes(customer) -> list[frappe._dict]:
	"""Credit notes for goods that still owe this customer something, oldest first."""
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "is_return": 1, "customer": customer, "outstanding_amount": ["<", 0]},
		fields=["name", "return_against", "outstanding_amount"],
		order_by="posting_date asc, creation asc",
		limit_page_length=0,
	)
	# Only goods: a gym's own credits are settled on the membership.
	ours = set(
		frappe.get_all(
			"Customer Order",
			filters={"sales_invoice": ["in", [r.return_against for r in rows] or [""]]},
			pluck="sales_invoice",
		)
	)
	return [r for r in rows if r.return_against in ours]


def credit_of(customer) -> float:
	"""What the shop is holding for this customer."""
	return flt(sum(-flt(r.outstanding_amount) for r in _held_notes(customer)), 2)


# --------------------------------------------------------------------------- #
# taking back
# --------------------------------------------------------------------------- #
def _wanted(si, items) -> dict[str, float]:
	"""``{line: how many come back now}``; every piece still out when ``items`` is not given."""
	back = pieces_back(si.name)
	left = {row.name: flt(row.qty - back.get(row.name, 0.0), 3) for row in si.items}
	if items in (None, ""):
		out = {line: qty for line, qty in left.items() if qty > 0}
		if not out:
			frappe.throw("All items on this invoice have already been returned.")
		return out
	names = {row.name: row for row in si.items}
	out = {}
	for raw in frappe.parse_json(items) if isinstance(items, str) else items:
		line, qty = raw.get("line"), flt(raw.get("qty"), 3)
		if not qty:
			continue
		if line not in names:
			frappe.throw("This item is not on the invoice.")
		row = names[line]
		if qty < 0:
			frappe.throw(f"{row.item_name}: enter a return quantity greater than zero.")
		if cint(frappe.db.get_value("UOM", row.uom, "must_be_whole_number")) and qty != int(qty):
			frappe.throw(f"{row.item_name}: the quantity must be a whole number.")
		out[line] = out.get(line, 0.0) + qty
		if out[line] > left[line]:
			frappe.throw(f"{row.item_name}: only {left[line]:g} can be returned on this invoice.")
	if not out:
		frappe.throw("Enter the quantity returned for at least one item.")
	return out


def _credit_note(si, wanted, reason):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	note = make_return_doc("Sales Invoice", si.name)
	for row in list(note.items):
		if row.sales_invoice_item not in wanted:
			note.remove(row)
			continue
		row.qty = -wanted[row.sales_invoice_item]
	for i, row in enumerate(note.items, 1):
		row.idx = i
	# The discount goes back in the same share as the goods it was given on.
	share = sum(-flt(r.qty) * flt(r.rate) for r in note.items) / flt(si.total) if flt(si.total) else 0
	note.apply_discount_on = "Net Total"
	note.discount_amount = -flt(flt(si.discount_amount) * share, 2)
	note.update_stock = si.update_stock
	note.update_outstanding_for_self = 0
	note.disable_rounded_total = 1
	note.set("advances", [])
	note.set("payment_schedule", [])
	note.set_posting_time = 1
	note.posting_date = note.due_date = getdate(today())
	# Now, never the moment of the bill: stock put back into the past would leave every
	# later sale, and the value on the shelf, waiting to be worked out again.
	note.posting_time = nowtime()
	note.cost_center = si.cost_center
	note.remarks = f"NetGainz: sales return. {reason}".strip()
	note.insert()
	note.submit()
	return note


@frappe.whitelist(methods=["POST"])
@once
def take_back(order, items=None, money=BACK, payment_mode="Cash", reason=None, reference=None) -> dict:
	"""Owner: goods came back on a bill, or (without ``items``) the bill is cancelled.

	``items`` is ``[{line, qty}]``. ``money`` says what happens to anything already paid
	for them: ``back`` gives it back by ``payment_mode``, ``keep`` holds it for the
	customer's next bill."""
	company = orders._ready()
	permissions.require_role(permissions.GYM_OWNER)
	doc = orders._locked(order)
	if not doc.sales_invoice:
		frappe.throw("This order has no invoice, so a return cannot be recorded.")
	if money not in (BACK, KEEP):
		frappe.throw("Select whether to refund the amount or keep it as credit.")
	if money == KEEP and doc.customer_name == orders.WALK_IN:
		frappe.throw("Credit cannot be kept for a walk-in customer. Refund the amount.")
	payment_mode = _payment_mode(payment_mode)
	si = frappe.get_doc("Sales Invoice", doc.sales_invoice, for_update=True)
	wanted = _wanted(si, items)

	messages = len(frappe.local.message_log)
	save_point = "take_back"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			note = _credit_note(si, wanted, (reason or "").strip())
			_net_off(si.name, note.name, company)
			payable, over = refunds._refundable_document(si.name, note.name)
			if payable and payable != note.name:
				frappe.throw("The return could not be recorded in the accounts. No changes were saved.")
			if payable and money == BACK:
				refunds.pay_refund(
					payable,
					over,
					payment_mode,
					company=company,
					reference_no=payments.reference_of(reference),
				)
			_clear_paise(si, company)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	del frappe.local.message_log[messages:]
	return {**orders.get_order(doc.name), "note": note.name}


def _clear_paise(si, company) -> None:
	"""Nothing is left on the bill but a rounding difference: close it."""
	left = flt(frappe.db.get_value("Sales Invoice", si.name, "outstanding_amount"), 2)
	back = pieces_back(si.name)
	if not 0 < left <= PAISE or any(flt(r.qty - back.get(r.name, 0.0), 3) > 0 for r in si.items):
		return
	je = frappe.new_doc("Journal Entry")
	je.update(
		{
			"voucher_type": "Journal Entry",
			"company": company,
			"posting_date": getdate(today()),
			"user_remark": f"NetGainz: rounding on returned invoice {si.name}",
			"accounts": [
				{
					"account": si.debit_to,
					"party_type": "Customer",
					"party": si.customer,
					"credit_in_account_currency": left,
					"reference_type": "Sales Invoice",
					"reference_name": si.name,
					"cost_center": si.cost_center,
				},
				{
					"account": frappe.db.get_value("Company", company, "round_off_account"),
					"debit_in_account_currency": left,
					"cost_center": si.cost_center,
				},
			],
		}
	)
	je.insert()
	je.submit()


# --------------------------------------------------------------------------- #
# the credit a customer holds
# --------------------------------------------------------------------------- #
def spend(sales_invoice, company) -> None:
	"""Set the customer's credit against this bill, oldest first, as far as it goes."""
	customer = frappe.db.get_value("Sales Invoice", sales_invoice, "customer")
	for note in _held_notes(customer):
		if flt(frappe.db.get_value("Sales Invoice", sales_invoice, "outstanding_amount")) <= EPSILON:
			break
		_net_off(sales_invoice, note.name, company)


@frappe.whitelist(methods=["POST"])
@once
def use_credit(order) -> dict:
	"""Pay a bill, or part of it, with the credit its customer holds."""
	company = orders._ready()
	doc = orders._locked(order)
	if not doc.sales_invoice:
		frappe.throw("Create the invoice before applying credit.")
	_lock_customer(doc.customer)
	if credit_of(doc.customer) <= EPSILON:
		frappe.throw(f"{doc.customer_name} has no credit balance.")
	messages = len(frappe.local.message_log)
	spend(doc.sales_invoice, company)
	del frappe.local.message_log[messages:]
	return orders.get_order(doc.name)


@frappe.whitelist(methods=["POST"])
@once
def give_back(customer, payment_mode="Cash", reference=None) -> dict:
	"""Owner: hand a customer the credit held for them, all of it."""
	company = orders._ready()
	permissions.require_role(permissions.GYM_OWNER)
	payment_mode = _payment_mode(payment_mode)
	_lock_customer(customer)
	held = _held_notes(customer)
	if not held:
		frappe.throw("There is no credit balance to refund.")
	save_point = "give_back"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			for note in held:
				refunds.pay_refund(
					note.name,
					-flt(note.outstanding_amount, 2),
					payment_mode,
					company=company,
					reference_no=payments.reference_of(reference),
				)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"given": flt(sum(-flt(n.outstanding_amount) for n in held), 2)}


def _lock_customer(customer) -> None:
	"""Two phones must not spend one credit twice."""
	frappe.db.sql("SELECT name FROM `tabCustomer` WHERE name = %s FOR UPDATE", customer)
