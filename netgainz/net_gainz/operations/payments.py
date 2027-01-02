# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What every payment shares, whoever it is from or to: its date, its reference, and
taking it back when it was entered by mistake.

A payment is reversed by cancelling its Payment Entry. The entry keeps its number and
says why; the invoice or bill it paid is due again.
"""

import frappe
from erpnext.accounts.utils import FiscalYearError, get_fiscal_year
from frappe.utils import escape_html, flt, formatdate, getdate, money_in_words, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, period_lock
from netgainz.net_gainz.operations.once import once

REVERSED, CANCELLED = "Reversed: ", "Cancelled: "


def money(value) -> str:
	"""1234567.5 -> 12,34,567.50"""
	whole, paise = f"{abs(flt(value)):.2f}".split(".")
	head, tail = whole[:-3], whole[-3:]
	groups = []
	while head:
		groups.insert(0, head[-2:])
		head = head[:-2]
	return f"{'-' if flt(value) < 0 else ''}{','.join([*groups, tail])}.{paise}"


def too_much(balance, after="") -> None:
	frappe.throw(f"The amount cannot be more than the balance due of ₹{money(balance)}{after}.")


def paid_day(paid_on, company):
	"""The day the money moved: today unless given, never ahead, and open in the books."""
	day = getdate(paid_on or today())
	if day > getdate(today()):
		frappe.throw("The payment date cannot be in the future.")
	try:
		get_fiscal_year(day, verbose=0, company=company)
	except FiscalYearError:
		frappe.throw(
			f"There is no financial year in the accounts for {formatdate(day)}. Check the payment date."
		)
	period_lock.assert_postable(day, company)
	return day


def reference_of(typed) -> str | None:
	"""A UPI, card or cheque number as it was typed, short enough to keep."""
	return " ".join((typed or "").split())[:140] or None


def reason_of(typed, what) -> str:
	reason = " ".join((typed or "").split())[:500]
	if not reason:
		frappe.throw(f"Enter the reason for {what}.")
	return reason


def keep_reason(doc, label, reason) -> None:
	"""On the entry itself for the screens, and as a comment that says who did it and when."""
	doc.db_set("remarks", f"{label}{reason}", update_modified=False)
	doc.add_comment("Comment", escape_html(f"{label}{reason}"))


def in_words(amount) -> str:
	"""An amount as it is written on a cheque: "Rupees Five Hundred and Ten Paise Only"."""
	text = money_in_words(amount, "INR").removeprefix("INR ")
	for old, new in (
		(",", ""),
		(" And ", " "),
		("Paisa", "Paise"),
		(" One Paise", " One Paisa"),
		("only.", "Only"),
	):
		text = text.replace(old, new)
	return f"Rupees {text}" if flt(amount) >= 1 else text


def made_on(doctype, name, own=()) -> list[dict]:
	"""Every payment set against one document, oldest first, the reversed ones included.
	``own`` are document numbers that stand in for a reference nobody typed."""
	rows = frappe.db.sql(
		"""SELECT pe.name, pe.posting_date AS date, pe.mode_of_payment AS mode, pe.reference_no AS reference,
			pe.docstatus, pe.remarks, SUM(ref.allocated_amount) AS amount
		FROM `tabPayment Entry Reference` ref
		INNER JOIN `tabPayment Entry` pe ON pe.name = ref.parent
		WHERE pe.docstatus IN (1, 2) AND ref.reference_doctype = %s AND ref.reference_name = %s
			AND ref.allocated_amount > 0
		GROUP BY pe.name ORDER BY pe.posting_date, pe.creation""",
		(doctype, name),
		as_dict=True,
	)
	return [
		frappe._dict(
			{
				"name": r.name,
				"date": r.date,
				"mode": r.mode,
				"amount": r.amount,
				"reference": None if r.reference in (name, *own) else r.reference,
				"reversed": r.docstatus == 2,
				"reason": (r.remarks or "").removeprefix(REVERSED) if r.docstatus == 2 else None,
			}
		)
		for r in rows
	]


def _orders_paid(pe) -> list[str]:
	"""The orders a customer's payment is for. Memberships and bookings keep their own
	records of what was paid, so theirs are not undone from here."""
	out, opening = [], False
	for ref in pe.references:
		if ref.reference_doctype == "Payment Entry":
			frappe.throw("Part of this payment has been refunded, so it cannot be reversed.")
		if ref.reference_doctype == "Sales Invoice" and (
			frappe.db.get_value("Sales Invoice", ref.reference_name, "is_opening") == "Yes"
		):
			opening = True
			continue
		field = {"Sales Invoice": "sales_invoice", "Sales Order": "sales_order"}.get(ref.reference_doctype)
		order = field and frappe.db.get_value("Customer Order", {field: ref.reference_name})
		if not order:
			frappe.throw("This payment is for a membership or booking and cannot be reversed here.")
		out.append(order)
	if not out and not opening:
		frappe.throw("This payment is for a membership or booking and cannot be reversed here.")
	return sorted(set(out))


@frappe.whitelist(methods=["POST"])
@once
def reverse(payment, reason=None) -> dict:
	"""Owner: a payment from a customer or to a supplier was entered by mistake."""
	from netgainz.net_gainz.operations import orders, returns

	permissions.require_role(permissions.GYM_OWNER)
	reason = reason_of(reason, "reversing this payment")
	if not payment or not frappe.db.exists("Payment Entry", payment):
		frappe.throw("Payment not found.")
	pe = frappe.get_doc("Payment Entry", payment)
	received = (pe.payment_type, pe.party_type) == ("Receive", "Customer")
	if not received and (pe.payment_type, pe.party_type) != ("Pay", "Supplier"):
		frappe.throw("Only payments from customers and payments to suppliers can be reversed.")
	# The order first and then the payment, the way every other action locks them.
	for order in _orders_paid(pe) if received else []:
		invoice = orders._locked(order).sales_invoice
		notes = returns.notes_on([invoice]) if invoice else []
		if any(returns.given_back(n.name) > 0 or returns.kept_on(n.name) > 0 for n in notes):
			frappe.throw(
				"A refund or credit has been given on this invoice, so its payments cannot be reversed."
			)
	pe = frappe.get_doc("Payment Entry", payment, for_update=True)
	if pe.docstatus != 1:
		frappe.throw("This payment has already been reversed.")
	period_lock.assert_postable(pe.posting_date, pe.company)
	save_point = "reverse_payment"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			pe.cancel()
		keep_reason(pe, REVERSED, reason)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"reversed": pe.name, "amount": flt(pe.paid_amount, 2)}


# --------------------------------------------------------------------------- #
# a customer's money that is not against any invoice
# --------------------------------------------------------------------------- #
def match(payment, doctype, name, company) -> float:
	"""Set what is unused of ``payment`` against ``name``: an invoice, or the refund that
	gave it back. Done by ERPNext's own Payment Reconciliation, like ``bookings._net_off``.
	Returns the amount matched."""
	pe = frappe.db.get_value(
		"Payment Entry", payment, ["party", "paid_from", "unallocated_amount"], as_dict=True, for_update=True
	)
	with billing._as_engine():
		pr = frappe.new_doc("Payment Reconciliation")
		pr.update(
			{
				"company": company,
				"party_type": "Customer",
				"party": pe.party,
				"receivable_payable_account": pe.paid_from,
				"invoice_name": name,
				"payment_name": payment,
			}
		)
		pr.get_unreconciled_entries()
		have = [p.as_dict() for p in pr.payments if p.reference_name == payment]
		due = [i.as_dict() for i in pr.invoices if (i.invoice_type, i.invoice_number) == (doctype, name)]
		if not have or not due:
			return 0.0
		pr.allocate_entries(frappe._dict({"invoices": due, "payments": have}))
		pr.reconcile()
	left = frappe.db.get_value("Payment Entry", payment, "unallocated_amount")
	return flt(flt(pe.unallocated_amount) - flt(left), 2)


def refund(payment, payment_mode, company, reference=None) -> float:
	"""Give a customer back what is unused of ``payment``."""
	from netgainz.net_gainz.accounting import payment_modes

	paid = frappe.get_doc("Payment Entry", payment)
	amount = flt(paid.unallocated_amount, 2)
	if amount <= 0:
		return 0.0
	day = paid_day(None, company)
	with billing._as_engine():
		pe = frappe.new_doc("Payment Entry")
		pe.update(
			{
				"payment_type": "Pay",
				"company": company,
				"posting_date": day,
				"reference_date": day,
				"party_type": "Customer",
				"party": paid.party,
				"mode_of_payment": payment_mode,
				"paid_from": payment_modes.paid_to_account(company, payment_mode) or paid.paid_to,
				"paid_to": paid.paid_from,
				"paid_amount": amount,
				"received_amount": amount,
				"cost_center": paid.cost_center,
				"reference_no": reference_of(reference),
			}
		)
		if not pe.reference_no and frappe.db.get_value("Account", pe.paid_from, "account_type") == "Bank":
			pe.reference_no = payment
		pe.insert()
		pe.submit()
	if match(payment, "Payment Entry", pe.name, company) != amount:
		frappe.throw("The refund could not be recorded in the accounts. No changes were saved.")
	return amount
