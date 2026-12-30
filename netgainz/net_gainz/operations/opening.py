# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What customers owed the business, and it owed suppliers, before it used the app.

Each amount is an ERPNext opening invoice: nothing was sold or bought through the app, so
it is no sale, no expense and no GST here, only money still due. After that it is received
and paid like any other. A customer's has its own ``OPEN-`` number, because the numbers on
GST invoices must run without a gap.
"""

import frappe
from erpnext.accounts.utils import FiscalYearError, get_fiscal_year
from frappe.model.naming import make_autoname
from frappe.utils import add_days, flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, currency, period_lock
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.operations import payments
from netgainz.net_gainz.operations.bookings import EPSILON, _company_or_throw
from netgainz.net_gainz.operations.once import once

LABEL = "Opening balance"


def offered() -> bool:
	"""Whether the screens offer it: to the owner of a business that sells and buys goods."""
	settings = frappe.get_cached_doc("Business Settings")
	return settings.get("vertical") == "Event Props" and permissions.GYM_OWNER in frappe.get_roles()


def _posting_day(day, company):
	"""The day it enters the accounts: its own, or the first day of the accounts when older."""
	try:
		get_fiscal_year(day, verbose=0, company=company)
		return day
	except FiscalYearError:
		first = frappe.get_all(
			"Fiscal Year",
			filters={"disabled": 0, "year_start_date": [">", day]},
			pluck="year_start_date",
			order_by="year_start_date asc",
			limit=1,
		)
		if not first:
			frappe.throw("There is no financial year in the accounts for this date.")
		return getdate(first[0])


def _party(kind, name) -> frappe._dict:
	from netgainz.net_gainz.operations import parties

	if kind not in ("customer", "supplier"):
		frappe.throw("Select customer or supplier.")
	label = f"{kind}_name"
	party = name and frappe.db.get_value(
		kind.title(), {"name": name, "disabled": 0}, ["name", label], as_dict=True
	)
	if not party:
		frappe.throw(f"{kind.title()} not found.")
	if kind == "customer":
		if parties._is_walk_in(party.customer_name):
			frappe.throw("Select a customer. An opening balance cannot be recorded for a walk-in.")
		if frappe.db.exists("Member", {"customer": name}):
			frappe.throw(f"{party.customer_name} is a member. Record what they owe on the member page.")
	return party


@frappe.whitelist(methods=["POST"])
@once
def add(kind, party, amount, date=None, number=None) -> dict:
	"""Owner: one unpaid bill from before. ``amount`` is what is still due on it, GST and
	all; ``date`` and ``number`` are the ones printed on it."""
	permissions.require_role(permissions.GYM_OWNER)
	company = _company_or_throw()
	currency.assert_paise_safe(company)
	_party(kind, party)
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("Enter an amount greater than zero.")
	day = getdate(date or today())
	if day > getdate(today()):
		frappe.throw("The date cannot be in the future.")
	number = " ".join((number or "").split())[:140]
	doctype = "Sales Invoice" if kind == "customer" else "Purchase Invoice"
	number_field, date_field = ("po_no", "po_date") if kind == "customer" else ("bill_no", "bill_date")
	# The party first, so the same bill typed on two phones is seen by the second one.
	frappe.db.sql(f"SELECT name FROM `tab{kind.title()}` WHERE name = %s FOR UPDATE", party)
	if number and frappe.db.get_value(
		doctype, {kind: party, number_field: number, "docstatus": 1}, "name", for_update=True
	):
		frappe.throw(f"{'Invoice' if kind == 'customer' else 'Bill'} {number} has already been entered.")
	posting = _posting_day(day, company)
	period_lock.assert_postable(posting, company, is_opening=True)
	account = frappe.db.get_value("Account", {"company": company, "account_type": "Temporary", "is_group": 0})
	if not account:
		frappe.throw("The accounts have no opening account. Complete the business setup first.")
	due = max(posting, getdate(add_days(day, 0 if kind == "customer" else 45)))

	save_point = "opening_balance"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			center = branch.branch_cost_center(None, company)
			doc = frappe.new_doc(doctype)
			doc.update(
				{
					kind: party,
					"company": company,
					"is_opening": "Yes",
					"set_posting_time": 1,
					"posting_date": posting,
					"due_date": due,
					number_field: number or (None if kind == "customer" else LABEL),
					date_field: day,
					"update_stock": 0,
					"disable_rounded_total": 1,
					"cost_center": center,
				}
			)
			doc.append(
				"items",
				{
					"item_name": LABEL,
					"description": LABEL,
					"qty": 1,
					"uom": "Nos",
					"conversion_factor": 1,
					"rate": amount,
					"income_account" if kind == "customer" else "expense_account": account,
					"cost_center": center,
				},
			)
			currency.pin_to_company_currency(doc, company)
			doc.flags.ignore_mandatory = True
			doc.insert(set_name=make_autoname("OPEN-.YYYY.-.####") if kind == "customer" else None)
			doc.submit()
			if flt(doc.outstanding_amount, 2) != amount:
				frappe.throw("The opening balance could not be recorded. No changes were saved.")
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"name": doc.name, "amount": amount}


def _open(name, for_update=False):
	if not name or not frappe.db.exists("Sales Invoice", {"name": name, "is_opening": "Yes"}):
		frappe.throw("Opening balance not found.")
	return frappe.get_doc("Sales Invoice", name, for_update=for_update)


@frappe.whitelist()
def get(name) -> dict:
	"""One opening balance of a customer and what was received on it. Not the front desk's."""
	permissions.require_role(permissions.GYM_OWNER, permissions.SALES, permissions.ACCOUNTANT)
	doc = _open(name)
	cancelled = doc.docstatus == 2
	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"number": doc.po_no or None,
		"date": str(doc.po_date or doc.posting_date),
		"total": flt(doc.grand_total, 2),
		"balance": 0.0 if cancelled else flt(doc.outstanding_amount, 2),
		"payments": payments.made_on("Sales Invoice", doc.name),
		"cancelled": cancelled,
		"cancel_reason": (doc.remarks or "").removeprefix(payments.CANCELLED) if cancelled else None,
	}


@frappe.whitelist(methods=["POST"])
@once
def cancel(name, reason=None) -> dict:
	"""Owner: a customer's opening balance was entered by mistake. A supplier's is
	cancelled like any purchase bill."""
	permissions.require_role(permissions.GYM_OWNER)
	reason = payments.reason_of(reason, "cancelling this opening balance")
	doc = _open(name, for_update=True)
	if doc.docstatus != 1:
		frappe.throw("This opening balance has already been cancelled.")
	if any(not p["reversed"] for p in payments.made_on("Sales Invoice", name)):
		frappe.throw("A payment is recorded on this opening balance. Reverse the payment, then cancel it.")
	if flt(doc.outstanding_amount, 2) != flt(doc.grand_total, 2):
		frappe.throw("Part of this opening balance has been settled, so it cannot be cancelled.")
	period_lock.assert_postable(doc.posting_date, doc.company, is_opening=True)
	save_point = "cancel_opening"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			doc.cancel()
		payments.keep_reason(doc, payments.CANCELLED, reason)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"cancelled": doc.name}


def unpaid() -> list[frappe._dict]:
	"""Customers' opening balances still due, newest first, in the shape of ``bills._billed``."""
	filters = {
		"docstatus": 1,
		"is_opening": "Yes",
		"is_return": 0,
		"company": _company_or_throw(),
		"outstanding_amount": [">", EPSILON],
	}
	centers = branch_mod.scope_cost_centers(branch_mod.scope(None))
	if centers is not None:
		filters["cost_center"] = ["in", centers or [""]]
	rows = frappe.get_all(
		"Sales Invoice",
		filters=filters,
		fields=[
			"name",
			"name as sales_invoice",
			"customer",
			"customer_name",
			"posting_date",
			"po_no",
			"po_date",
			"grand_total",
			"outstanding_amount as balance",
		],
		limit_page_length=0,
	)
	for r in rows:
		r.opening = True
		r.balance = flt(r.balance, 2)
		r.delivered_on = r.po_date or r.posting_date
	return sorted(rows, key=lambda r: r.delivered_on, reverse=True)
