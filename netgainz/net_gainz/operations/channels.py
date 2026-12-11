# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Booking apps — money held by the app, then paid out, less its cut.

When a customer books through an app, the customer pays the APP. The business has
earned the money and been paid by its customer, but it has not received a rupee: the
app is holding it. Days later a payout arrives for less than the bookings came to,
because the app kept its commission. Three things are true at once, and this module
keeps the books saying all three, on rails that already exist:

* **The booking is paid.** The amount paid in the app is an ordinary Payment Entry
  against the booking's invoice (``bookings.create_booking(channel=...)``), so it is
  collected cash to Profit First on the day the customer paid — exactly like UPI.
* **The money is not in the bank.** That payment lands in the channel's "held"
  ledger, not the bank ledger. The ledger's balance — ``held`` everywhere below — is
  what the app owes the business today. Nothing is stored; it is read from the books.
* **A payout settles it.** :func:`record_payout` moves what arrived from the held
  ledger to the bank (an Internal Transfer, which is not income — the income was
  counted when the customer paid) and files what the app kept as a Pass-Through
  expense paid "from" the held ledger. So the held balance falls by the whole
  payout, the bank rises by what actually arrived, and the cut comes off Real
  Revenue rather than sitting in operating expenses.

Deliberately NOT here: TDS the app may deduct under section 194-O, and the GST the
app charges on its own commission (an input credit for a registered business). Both
arrive inside "what the app kept"; splitting them out needs the app's statement and
an accountant's say on the treatment, so today the whole difference is one expense.
"""

from __future__ import annotations

import frappe
from frappe.utils import cint, flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting import currency, payment_modes, period_lock
from netgainz.net_gainz.doctype.booking_channel.booking_channel import ensure_commission_category
from netgainz.net_gainz.profit_first import accounts as pf_accounts

EPSILON = 0.005
CHANNEL_FIELDS = ["name", "channel_name", "is_active", "commission_percent", "clearing_account"]


def _company_or_throw() -> str:
	company = pf_accounts.default_company()
	if not company:
		frappe.throw("No default Company is set. Create or set a Company in ERPNext first.")
	return company


# --------------------------------------------------------------------------- #
# what the app is holding
# --------------------------------------------------------------------------- #
def ledger_balances(accounts) -> dict[str, float]:
	"""``{account: balance as of today}`` straight from the general ledger."""
	accounts = [a for a in set(accounts or []) if a]
	if not accounts:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT account, SUM(debit - credit)
		FROM `tabGL Entry`
		WHERE account IN %(accounts)s
		  AND is_cancelled = 0
		  AND posting_date <= %(today)s
		GROUP BY account
		""",
		{"accounts": tuple(accounts), "today": getdate(today())},
	)
	return {account: flt(balance, 2) for account, balance in rows}


def held(channel) -> float:
	"""What the app owes the business today: the held ledger's balance."""
	account = frappe.db.get_value("Booking Channel", channel, "clearing_account")
	return ledger_balances([account]).get(account, 0.0) if account else 0.0


def _channel(name):
	if not name or not frappe.db.exists("Booking Channel", name):
		frappe.throw(f"There is no booking app called {name}.")
	return frappe.get_doc("Booking Channel", name)


def _rows(channels, show_money=True) -> list[dict]:
	balances = ledger_balances([c.clearing_account for c in channels]) if show_money else {}
	last_payouts = dict(
		frappe.get_all(
			"Channel Payout",
			filters={"channel": ["in", [c.name for c in channels] or [""]]},
			fields=["channel", "max(payout_date)"],
			group_by="channel",
			as_list=True,
		)
	)
	return [
		{
			"name": c.name,
			"channel_name": c.channel_name,
			"is_active": cint(c.is_active),
			"commission_percent": flt(c.commission_percent),
			"held": balances.get(c.clearing_account, 0.0) if show_money else None,
			"last_payout_on": str(last_payouts[c.name]) if last_payouts.get(c.name) else None,
		}
		for c in channels
	]


@frappe.whitelist()
def list_channels(include_inactive=0) -> dict:
	"""The booking apps and what each is holding.

	An app that has been switched off but still holds money is listed regardless — the
	money is still owed. A login limited to one branch gets the names (the booking form
	needs them) but not the money, which is the whole business's."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	show_money = not branch_mod.is_branch_limited()
	channels = frappe.get_all(
		"Booking Channel",
		fields=CHANNEL_FIELDS,
		order_by="is_active desc, channel_name asc",
		limit_page_length=0,
	)
	rows = _rows(channels, show_money)
	if not cint(include_inactive):
		rows = [r for r in rows if r["is_active"] or abs(flt(r["held"])) > EPSILON]
	return {
		"channels": rows,
		"held_total": flt(sum(flt(r["held"]) for r in rows), 2) if show_money else None,
	}


@frappe.whitelist(methods=["POST"])
def save_channel(channel_name=None, commission_percent=0, is_active=1, name=None) -> dict:
	"""Owner: add a booking app, or (``name`` given) change its cut or switch it
	off / on. An app is never renamed: its name is its ledger's and its way of paying."""
	permissions.require_role(permissions.GYM_OWNER)

	if name:
		doc = _channel(name)
	else:
		doc = frappe.new_doc("Booking Channel")
		doc.channel_name = channel_name
	doc.commission_percent = flt(commission_percent)
	doc.is_active = cint(is_active)
	doc.save(ignore_permissions=True)
	return _rows([doc])[0]


@frappe.whitelist()
def channel_statement(channel, limit=50) -> dict:
	"""One app's account: what customers paid into it, what was refunded through it,
	and the payouts that have come out — newest first."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	branch_mod.require_all_branches("A booking app's statement")

	doc = _channel(channel)
	limit = max(1, min(cint(limit) or 50, 500))
	entries = frappe.get_all(
		"Payment Entry",
		filters={
			"docstatus": 1,
			"mode_of_payment": doc.mode_of_payment or doc.name,
			"payment_type": ["in", ["Receive", "Pay"]],
		},
		fields=["name", "posting_date", "payment_type", "paid_amount"],
		order_by="posting_date desc, creation desc",
		limit_page_length=limit,
	)

	# Payment -> invoice (or the credit note's original) -> booking.
	invoice_of = {}
	if entries:
		for ref in frappe.get_all(
			"Payment Entry Reference",
			filters={"parent": ["in", [e.name for e in entries]], "reference_doctype": "Sales Invoice"},
			fields=["parent", "reference_name"],
			limit_page_length=0,
		):
			invoice_of.setdefault(ref.parent, ref.reference_name)
	originals = (
		dict(
			frappe.get_all(
				"Sales Invoice",
				filters={"name": ["in", list(set(invoice_of.values()))], "is_return": 1},
				fields=["name", "return_against"],
				as_list=True,
			)
		)
		if invoice_of
		else {}
	)
	invoice_of = {entry: originals.get(invoice, invoice) for entry, invoice in invoice_of.items()}
	bookings = (
		{
			b.sales_invoice: b
			for b in frappe.get_all(
				"Facility Booking",
				filters={"sales_invoice": ["in", list(set(invoice_of.values()))]},
				fields=[
					"name",
					"sales_invoice",
					"customer_name",
					"facility_name",
					"facility",
					"booking_date",
				],
				limit_page_length=0,
			)
		}
		if invoice_of
		else {}
	)

	payments = []
	for entry in entries:
		booking = bookings.get(invoice_of.get(entry.name)) or frappe._dict()
		payments.append(
			{
				"payment_entry": entry.name,
				"posting_date": str(entry.posting_date),
				"amount": flt(entry.paid_amount, 2),
				"kind": "refund" if entry.payment_type == "Pay" else "payment",
				"booking": booking.get("name"),
				"customer_name": booking.get("customer_name"),
				"facility_name": booking.get("facility_name") or booking.get("facility"),
				"booking_date": str(booking.booking_date) if booking.get("booking_date") else None,
			}
		)

	payouts = frappe.get_all(
		"Channel Payout",
		filters={"channel": doc.name},
		fields=["name", "payout_date", "gross", "fees", "received", "reference"],
		order_by="payout_date desc, creation desc",
		limit_page_length=limit,
	)
	return {
		"channel": doc.name,
		"channel_name": doc.channel_name,
		"held": held(doc.name),
		"commission_percent": flt(doc.commission_percent),
		"payments": payments,
		"payouts": [
			{
				"name": p.name,
				"payout_date": str(p.payout_date),
				"gross": flt(p.gross),
				"fees": flt(p.fees),
				"received": flt(p.received),
				"reference": p.reference,
			}
			for p in payouts
		],
	}


# --------------------------------------------------------------------------- #
# a payout
# --------------------------------------------------------------------------- #
def _post_fee(doc, fees, day, company) -> str:
	"""File what the app kept: a submitted Pass-Through Expense paid "from" the held
	ledger, so the cut reaches Profit First and the held balance falls by it.

	An Expense normally reaches the ledger only while "Post Expenses to Ledger" is on.
	This one is posted regardless. The switch decides whether day-to-day spending is
	kept in the books; here the books already hold the other half of the payout (the
	bank transfer), and without the fee the held ledger would go on showing money the
	app has already kept. The entry is linked on the Expense like any other, so
	turning the switch on later can never post it a second time.
	"""
	expense = frappe.get_doc(
		{
			"doctype": "Expense",
			"date": day,
			"category": doc.expense_category or ensure_commission_category(company),
			"amount": fees,
			"payment_mode": doc.name,
			"vendor": doc.channel_name,
			"company": company,
			"notes": f"Kept by {doc.channel_name} out of its payout",
		}
	)
	expense.flags.ignore_permissions = True
	expense.insert()
	expense.submit()
	if not expense.journal_entry:
		if not expense._expense_account():
			frappe.throw(
				"The books have no expense ledger for booking app commission, "
				"so this payout cannot be recorded yet."
			)
		expense.db_set("journal_entry", expense._post_journal_entry())
	return expense.name


def _transfer_to_bank(doc, received, day, reference, company) -> str:
	"""What actually arrived: held ledger -> the bank. An Internal Transfer, so it is
	not income a second time — the income was counted when the customer paid."""
	bank = frappe.get_cached_value(
		"Company", company, "default_bank_account"
	) or payment_modes._ensure_default_bank_account(company)
	if not bank:
		frappe.throw(f"No bank account could be found or created for {company} to receive this payout.")

	pe = frappe.new_doc("Payment Entry")
	pe.payment_type = "Internal Transfer"
	pe.company = company
	pe.posting_date = day
	pe.paid_from = doc.clearing_account
	pe.paid_to = bank
	pe.paid_amount = received
	pe.received_amount = received
	# Mandatory for a bank transaction; the owner often has nothing to type.
	pe.reference_no = (reference or "").strip() or f"{doc.channel_name} payout"
	pe.reference_date = day
	pe.cost_center = frappe.get_cached_value("Company", company, "cost_center")
	pe.custom_remarks = 1
	pe.remarks = f"NetGainz: payout from {doc.channel_name}"
	pe.insert(ignore_permissions=True)
	pe.submit()
	return pe.name


@frappe.whitelist(methods=["POST"])
def record_payout(channel, received, fees=0, payout_date=None, reference=None, notes=None) -> dict:
	"""Owner: the app paid out. ``received`` reached the bank; ``fees`` is what the
	app kept. Together they cannot be more than the app is holding."""
	permissions.require_role(permissions.GYM_OWNER)
	branch_mod.require_all_branches("Booking app payouts")

	doc = _channel(channel)
	company = _company_or_throw()
	currency.assert_paise_safe(company)

	received, fees = flt(received, 2), flt(fees, 2)
	if received <= 0:
		frappe.throw("How much reached your bank? The amount must be greater than zero.")
	if fees < 0:
		frappe.throw("What the app kept cannot be less than zero.")
	day = getdate(payout_date or today())
	if day > getdate(today()):
		frappe.throw("A payout cannot be dated in the future.")
	period_lock.assert_postable(day, company)

	gross = flt(received + fees, 2)
	holding = held(doc.name)
	if gross > holding + EPSILON:
		frappe.throw(
			f"Going by the bookings entered, {doc.channel_name} is holding {holding:,.2f} for you, "
			f"but this payout comes to {gross:,.2f} ({received:,.2f} received and {fees:,.2f} kept "
			"by the app). A booking that was paid in the app has probably not been entered yet. "
			"Enter it, then record the payout."
		)

	save_point = "channel_payout"
	frappe.db.savepoint(save_point)
	try:
		expense = _post_fee(doc, fees, day, company) if fees > 0 else None
		payment_entry = _transfer_to_bank(doc, received, day, reference, company)
		payout = frappe.get_doc(
			{
				"doctype": "Channel Payout",
				"channel": doc.name,
				"payout_date": day,
				"received": received,
				"fees": fees,
				"gross": gross,
				"expense": expense,
				"payment_entry": payment_entry,
				"reference": reference,
				"notes": notes,
			}
		).insert(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise

	return {
		"payout": payout.name,
		"gross": gross,
		"fees": fees,
		"received": received,
		"held_after": held(doc.name),
		"expense": expense,
		"payment_entry": payment_entry,
	}
