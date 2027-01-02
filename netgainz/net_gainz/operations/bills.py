# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Billing: record a sale, take the money, hand over a GST tax invoice.

A bill is a Customer Order made and delivered in one step, so a counter sale and an
order promised for next week share one record, one set of books and one invoice. The
invoice is drawn once, by ``paper``, and shown, printed and sent from it.
"""

import frappe
from frappe.query_builder.functions import Max
from frappe.utils import add_days, cint, flt, get_first_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.doctype.customer_order.customer_order import DELIVERED
from netgainz.net_gainz.operations import business, opening, orders, paper, payments, returns
from netgainz.net_gainz.operations.bookings import EPSILON, _payment_mode
from netgainz.net_gainz.operations.once import once

SHOWN = 100


def _desk():
	permissions.require_role(*permissions.SEES_SALES)


@frappe.whitelist(methods=["POST"])
@once
def create_bill(
	customer_name,
	items,
	paid=0,
	payment_mode="Cash",
	phone=None,
	gstin=None,
	address=None,
	discount=0,
	paid_in_full=0,
	use_credit=0,
	reference=None,
	source=None,
	delivery=None,
):
	"""Record a sale and raise its invoice. ``paid`` is what the customer gave now;
	``paid_in_full`` leaves working that out, to the paisa, to the books. ``use_credit``
	sets the credit this customer holds against the bill first. ``source`` is the estimate or
	the draft it is made from, and ``delivery`` where the goods go (see ``create_order``)."""
	save_point = "bill"
	frappe.db.savepoint(save_point)
	try:
		order = orders.create_order(
			customer_name,
			items,
			phone=phone,
			gstin=gstin,
			address=address,
			discount=discount,
			source=source,
			counter_sale=True,
			delivery=delivery,
		)
		if cint(use_credit) and customer_name != orders.WALK_IN:
			return _bill_on_credit(order, flt(paid, 2), payment_mode, cint(paid_in_full), reference)
		paid = order["balance"] if cint(paid_in_full) else flt(paid, 2)
		if customer_name == orders.WALK_IN and paid < order["balance"] - EPSILON:
			frappe.throw("Select a customer. A walk-in sale must be paid in full.")
		return orders.deliver(order["name"], paid, payment_mode, reference)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise


def _bill_on_credit(order, paid, payment_mode, in_full, reference=None) -> dict:
	company = orders._ready()
	returns._lock_customer(order["customer"])
	bill = orders.deliver(order["name"], 0, payment_mode)
	messages = len(frappe.local.message_log)
	returns.spend(bill["bill_no"], company)
	del frappe.local.message_log[messages:]
	_take_rest(bill["bill_no"], paid, payment_mode, in_full, company, reference, " after credit")
	return orders.get_order(order["name"])


def _take_rest(invoice, paid, payment_mode, in_full, company, reference, after) -> float:
	"""Money given now for what other credit left unpaid; returns what is still due."""
	left, center = frappe.db.get_value("Sales Invoice", invoice, ["outstanding_amount", "cost_center"])
	left = flt(left, 2)
	if in_full:
		paid = left
	if paid > left + EPSILON:
		payments.too_much(left, after)
	if paid > EPSILON:
		with billing._as_engine():
			orders._take(
				"Sales Invoice",
				invoice,
				paid,
				_payment_mode(payment_mode),
				center,
				company,
				reference=reference,
			)
	return flt(left - paid, 2)


@frappe.whitelist(methods=["POST"])
@once
def correct_bill(
	order,
	items,
	reason=None,
	customer_name=None,
	phone=None,
	discount=0,
	paid=0,
	payment_mode="Cash",
	paid_in_full=0,
	money="back",
	reference=None,
	delivery=None,
) -> dict:
	"""Owner: an invoice has a mistake on it. The old one is cancelled by a credit note and
	a new one takes its place, with whatever was already paid moved across.

	``paid`` is money given now when the new one is for more. When it is for less, ``money``
	says whether the difference goes ``back`` by ``payment_mode`` or is ``keep``-ed as credit.
	Without a ``delivery`` the new one goes to the same address, for the same customer."""
	company = orders._ready()
	permissions.require_role(permissions.GYM_OWNER)
	old = orders._locked(order)
	if not old.sales_invoice:
		frappe.throw("This order has no invoice yet, so there is nothing to correct.")
	reason = payments.reason_of(reason, "correcting this invoice")
	if money not in (returns.BACK, returns.KEEP):
		frappe.throw("Select whether to refund the difference or keep it as credit.")
	si = frappe.get_doc("Sales Invoice", old.sales_invoice, for_update=True)
	if returns.notes_on([si.name]):
		frappe.throw(
			"This invoice is cancelled or has a sales return, so it cannot be corrected. Create a new invoice."
		)
	customer_name = " ".join((customer_name or old.customer_name).split())
	same = customer_name.lower() == old.customer_name.lower()
	if not same and flt(si.grand_total - si.outstanding_amount, 2) > EPSILON:
		frappe.throw(
			f"A payment from {old.customer_name} is recorded on this invoice. To change the customer, "
			"reverse the payment first, then enter it again on the corrected invoice."
		)
	walk_in = customer_name.lower() == orders.WALK_IN.lower()

	messages = len(frappe.local.message_log)
	save_point = "correct_bill"
	frappe.db.savepoint(save_point)
	try:
		note = returns.credit(si, returns._wanted(si, None), f"Invoice corrected: {reason}", company)
		new = orders.create_order(
			old.customer_name if same else customer_name,
			items,
			phone=phone or (old.phone if same else None),
			discount=discount,
			counter_sale=True,
			delivery=orders._place(si.shipping_address_name) if delivery is None and same else delivery,
		)
		frappe.db.set_value("Customer Order", new["name"], "corrects", old.name, update_modified=False)
		invoice = orders.deliver(new["name"], 0)["bill_no"]
		if same:
			returns._net_off(invoice, note, company)
		due = _take_rest(
			invoice,
			flt(paid, 2),
			payment_mode,
			cint(paid_in_full),
			company,
			reference,
			" after earlier payments",
		)
		if walk_in and due > EPSILON:
			frappe.throw("Select a customer. A walk-in sale must be paid in full.")
		if money == returns.BACK or walk_in:
			returns.refund_note(note, _payment_mode(payment_mode), company, reference)
		# Transport and the like was spent on the sale, whichever invoice it ends up on.
		frappe.db.set_value("Expense", {"customer_order": old.name}, "customer_order", new["name"])
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	del frappe.local.message_log[messages:]
	return orders.get_order(new["name"])


@frappe.whitelist(methods=["POST"])
@once
def collect(order, amount, payment_mode="Cash", paid_on=None, reference=None) -> dict:
	"""Take money still owed on a bill."""
	company = orders._ready()
	doc = orders._locked(order)
	if not doc.sales_invoice:
		frappe.throw("Create the invoice before receiving payment.")
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("Enter an amount greater than zero.")
	payment_mode = _payment_mode(payment_mode)
	si = frappe.db.get_value(
		"Sales Invoice",
		doc.sales_invoice,
		["outstanding_amount", "cost_center"],
		as_dict=True,
		for_update=True,
	)
	if amount > flt(si.outstanding_amount, 2) + EPSILON:
		payments.too_much(si.outstanding_amount)
	with billing._as_engine():
		orders._take(
			"Sales Invoice",
			doc.sales_invoice,
			amount,
			payment_mode,
			si.cost_center,
			company,
			paid_on,
			reference,
		)
	return orders.get_order(doc.name)


# --------------------------------------------------------------------------- #
# the home screen
# --------------------------------------------------------------------------- #
def _whole_percent(discount, items) -> int:
	"""10 when the discount is exactly ten percent of ``items``; 0 when it is just a sum."""
	pct = round(100 * flt(discount) / flt(items)) if flt(items) else 0
	return pct if pct and flt(flt(items) * pct / 100, 2) == flt(discount, 2) else 0


def _billed(filters=None) -> list:
	"""Every bill this login may see, newest first, each with ``balance`` still owed."""
	rows = frappe.get_all(
		"Customer Order",
		filters=branch_mod.filter_by_branch({"status": DELIVERED, **(filters or {})}, branch_mod.scope(None)),
		fields=["name", "customer", "customer_name", "delivered_on", "grand_total", "sales_invoice"],
		order_by="delivered_on desc, creation desc",
		limit_page_length=0,
	)
	made = {}
	if rows:
		made = {
			si.name: si
			for si in frappe.get_all(
				"Sales Invoice",
				filters={"name": ["in", [r.sales_invoice for r in rows]]},
				fields=["name", "outstanding_amount", "earlier_number"],
				limit_page_length=0,
			)
		}
	back = returns.returned_on([r.sales_invoice for r in rows])
	for r in rows:
		si = made.get(r.sales_invoice) or {}
		r.balance = flt(si.get("outstanding_amount"), 2)
		r.earlier_number = si.get("earlier_number")
		r.returned = back.get(r.sales_invoice, 0.0)
		r.billed = flt(r.grand_total, 2)
		# What the sale is worth now; nothing when all of it came back.
		r.grand_total = max(0.0, flt(r.billed - r.returned, 2))
		r.cancelled = bool(r.returned) and r.grand_total <= returns.PAISE
		if r.cancelled:
			r.grand_total = 0.0
	return rows


def _line(r) -> dict:
	return {
		"name": r.name,
		"customer_name": r.customer_name,
		"date": str(r.delivered_on),
		"bill_no": r.sales_invoice,
		"earlier_number": r.get("earlier_number"),
		"total": flt(r.get("billed") if r.get("cancelled") else r.grand_total),
		"balance": r.balance,
		"cancelled": bool(r.get("cancelled")),
		"returned": flt(r.get("returned")),
		"opening": bool(r.get("opening")),
	}


@frappe.whitelist()
def overview() -> dict:
	"""This month's billing, the last seven days, what is owed, and the latest bills."""
	_desk()
	rows = _billed()
	now = getdate(today())
	sales = [r for r in rows if not r.cancelled]
	month = [r for r in sales if r.delivered_on >= get_first_day(now)]
	billed = flt(sum(flt(r.grand_total) for r in month), 2)
	unpaid = flt(sum(r.balance for r in month), 2)
	days = [add_days(now, -back) for back in range(6, -1, -1)]
	todays = [r for r in sales if r.delivered_on == now]
	before = opening.unpaid()
	owing = [r for r in [*rows, *before] if r.balance > EPSILON]
	return {
		"month": {"bills": len(month), "billed": billed, "collected": flt(billed - unpaid, 2)},
		"today": {"bills": len(todays), "billed": flt(sum(flt(r.grand_total) for r in todays), 2)},
		"to_collect": {"bills": len(owing), "amount": flt(sum(r.balance for r in owing), 2)},
		"days": [
			{"day": str(d), "billed": flt(sum(flt(r.grand_total) for r in rows if r.delivered_on == d), 2)}
			for d in days
		],
		"bills": [
			# The latest, and every unpaid one however old: "to collect" must add up.
			_line(r)
			for i, r in enumerate(rows)
			if i < SHOWN or r.balance > EPSILON
		]
		# What was due before the app was used is due, but was not sold here.
		+ [_line(r) for r in before],
	}


def last_used(doctype, party) -> dict[str, str]:
	"""When each customer or supplier was last billed, so the usual ones are offered first."""
	table = frappe.qb.DocType(doctype)
	rows = (
		frappe.qb.from_(table)
		.select(table[party], Max(table.creation))
		.where((table.docstatus == 1) & (table.is_return == 0))
		.groupby(table[party])
		.run()
	)
	return {name: str(when) for name, when in rows}


@frappe.whitelist()
def bill_options() -> dict:
	"""What the New bill screen needs: GST rates this business bills, and known customers.
	A supplier's bill is entered with the same rates, without the customers."""
	permissions.require_role(*permissions.SEES_STOCK)
	from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates

	customers = []
	if permissions.has_role(*permissions.SEES_SALES):
		customers = frappe.get_all(
			"Customer",
			filters={"disabled": 0},
			fields=["name", "customer_name", "mobile_no", "gstin", "customer_primary_address as addressed"],
			order_by="customer_name asc",
			limit_page_length=0,
		)
		last = last_used("Sales Invoice", "customer")
		held = returns.holders()
		for c in customers:
			c.credit = held.get(c.name, 0.0)
			c.last = last.get(c.name)
			c.addressed = bool(c.addressed)
	latest = frappe.get_all(
		"Goods Item",
		filters={"track_stock": 1},
		fields=["gst_rate", "gst_hsn_code"],
		order_by="creation desc",
		limit_page_length=1,
	)
	return {
		"gst_rates": billable_tax_rates(),
		# From this much before GST the customer's address is required; None when there is no GST.
		"address_from": orders.ADDRESS_FROM
		if frappe.db.get_value("Company", orders._company_or_throw(), "gstin")
		else None,
		"customers": customers,
		# New goods are usually of the same kind as the last ones; work and transport are not.
		"new_item": latest[0] if latest else {"gst_rate": 18, "gst_hsn_code": ""},
	}


# --------------------------------------------------------------------------- #
# the invoice itself
# --------------------------------------------------------------------------- #
def _state(name, code) -> str:
	"""A state and its GST code, as the rules ask: "Tamil Nadu (33)"."""
	return f"{name} ({code})".replace(" ", "\u00a0") if name and code else name or ""


def _address_lines(name, code=False) -> list[str]:
	"""An address for the paper; with ``code``, the GST code of its state too."""
	if not name:
		return []
	a = frappe.db.get_value(
		"Address",
		name,
		["address_line1", "address_line2", "city", "state", "pincode", "gst_state_number"],
		as_dict=True,
	)
	# The PIN code stays on the line of its city.
	place = "\u00a0".join(p for p in (a.city, a.pincode) if p)
	state = _state(a.state, code and a.gst_state_number)
	return [p for p in (a.address_line1, a.address_line2, ", ".join(x for x in (place, state) if x)) if p]


def _tax_table(si, sign) -> list[dict]:
	"""Taxable value and tax for each HSN/SAC and GST rate, as a GST return asks for them.
	Goods without GST are in it beside taxed ones, so that it adds up to the invoice."""
	out: dict[tuple, dict] = {}
	for row in si.items:
		rates = {
			t.upper(): flt(row.get(f"{t}_rate"))
			for t in ("cgst", "sgst", "igst")
			if flt(row.get(f"{t}_rate"))
		}
		key = (row.get("gst_hsn_code") or "", *sorted(rates.items()))
		line = out.setdefault(
			key,
			{
				"hsn": key[0],
				"rate": sum(rates.values()),
				"rates": rates,
				"taxable": 0.0,
				"tax": dict.fromkeys(rates, 0.0),
			},
		)
		line["taxable"] = flt(line["taxable"] + sign * flt(row.net_amount), 2)
		for t in rates:
			line["tax"][t] = flt(line["tax"][t] + sign * flt(row.get(f"{t.lower()}_amount")), 2)
	return list(out.values()) if any(line["rates"] for line in out.values()) else []


def _bill(order, note=None) -> dict:
	"""Everything printed on the invoice, read from the books; or on one of its credit notes."""
	_desk()
	if not order or not frappe.db.exists("Customer Order", order):
		frappe.throw("Invoice not found.")
	branch_mod.assert_can_see("Customer Order", order)
	doc = frappe.get_doc("Customer Order", order)
	if not doc.sales_invoice:
		frappe.throw("This order has no invoice yet. The invoice is created on delivery.")
	if note and note not in [n.name for n in returns.notes_on([doc.sales_invoice])]:
		frappe.throw("This credit note does not belong to this invoice.")
	si = frappe.get_doc("Sales Invoice", note or doc.sales_invoice)
	# A credit note is minus everywhere in the books, and plain figures on paper.
	sign = -1 if note else 1
	lines = []
	for row in si.items:
		lines.append(
			{
				"name": row.item_name,
				"hsn": row.get("gst_hsn_code") or "",
				"qty": f"{sign * flt(row.qty):g}",
				"unit": row.uom,
				"rate": flt(row.rate, 2),
				"gst": flt(row.get("cgst_rate")) + flt(row.get("sgst_rate")) + flt(row.get("igst_rate")),
				"total": sign * flt(row.amount, 2),
			}
		)
	taxes = {}
	for t in si.taxes:
		if flt(t.tax_amount):
			label = next((k for k in ("CGST", "SGST", "IGST") if k in t.account_head.upper()), t.description)
			taxes[label] = flt(taxes.get(label, 0.0) + sign * flt(t.tax_amount), 2)
	tax_table = _tax_table(si, sign)
	rates = {tuple(sorted(row["rates"].items())) for row in tax_table}
	# One rate on the whole invoice goes beside CGST and SGST; mixed ones are in the table.
	one_rate = tax_table[0]["rates"] if len(rates) == 1 else {}
	# The GSTIN it was made with, whatever the business has now.
	gstin = si.get("company_gstin") or (
		frappe.db.get_value("Company", si.company, "gstin") if si.taxes else None
	)
	registered = bool(gstin)
	total = sign * flt(si.grand_total, 2)
	notes = [] if note else returns.notes_on([si.name])
	back = flt(sum(n.amount for n in notes), 2)
	# On a credit note, the money that went the other way.
	received = [
		{**p, "date": paper.day(p["date"])}
		for p in (returns.paid_back_on(note) if note else orders._came_back(doc)["payments"])
		if not p.get("reversed")
	]
	delivery = si.get("shipping_address_name") if not note else None
	code, _dash, state = (si.get("place_of_supply") or "").partition("-")
	balance = 0.0 if note else flt(si.outstanding_amount, 2)
	cancelled = bool(back) and total - back <= returns.PAISE
	replaces = doc.corrects and not note and orders._other(doc.corrects)
	replaced_by = cancelled and orders._other(frappe.db.get_value("Customer Order", {"corrects": doc.name}))
	return {
		"title": "Credit Note" if note else "Tax Invoice" if registered else "Invoice",
		"against": frappe._dict(number=doc.sales_invoice, date=paper.day(doc.delivered_on)) if note else None,
		"given_back": returns.given_back(note) if note else 0.0,
		"held": returns.kept_on(note) if note else 0.0,
		**business.on_bill(si.company, si.name, 0.0 if cancelled else balance, si.creation),
		"number": si.name,
		"earlier_number": si.get("earlier_number"),
		"date": paper.day(si.posting_date),
		"seller": {
			"name": si.company,
			"lines": _address_lines(si.get("company_address")),
			"gstin": gstin,
		},
		"buyer": {
			"name": doc.customer_name,
			"lines": _address_lines(si.customer_address, registered),
			"gstin": si.get("billing_address_gstin"),
			"phone": doc.phone,
		},
		"deliver": _address_lines(delivery, registered) if delivery != si.customer_address else [],
		"place_of_supply": _state(state, code) if registered else "",
		"reverse_charge": "Yes" if si.get("is_reverse_charge") else "No",
		"order_no": doc.name if getdate(doc.order_date) < getdate(doc.delivered_on) else None,
		"lines": lines,
		"registered": registered,
		"subtotal": sign * flt(si.total, 2),
		"discount": sign * flt(si.discount_amount, 2),
		"discount_pct": _whole_percent(si.discount_amount, si.total),
		"taxable": sign * flt(si.net_total, 2),
		"taxes": [{"label": k, "amount": taxes[k], "rate": one_rate.get(k)} for k in sorted(taxes)],
		"total": total,
		"returned": back,
		"notes": notes,
		"tax_table": tax_table,
		"payments": received,
		"refunded": flt(sum(returns.given_back(n.name) for n in notes), 2),
		"credited": flt(sum(returns.kept_on(n.name) for n in notes), 2),
		"cancelled": cancelled,
		"replaces": replaces["bill_no"] if replaces else None,
		"replaced_by": replaced_by["bill_no"] if replaced_by else None,
		"paid": flt(total - back - balance, 2),
		"balance": balance,
		"words": payments.in_words(total),
	}


def _render(order, note=None) -> tuple[str, str]:
	bill = _bill(order, note)
	return bill["number"], paper.draw(bill)


@frappe.whitelist()
def bill_html(order, note=None) -> str:
	"""The invoice, or a credit note on it, as a page for showing and printing."""
	return _render(order, note)[1]


@frappe.whitelist()
def bill_pdf(order, note=None):
	"""The same invoice as an A4 PDF file."""
	send_pdf(*_render(order, note))


def send_pdf(number, html) -> None:
	from frappe.utils.pdf import get_pdf

	# The page has its own margins. Frappe takes the top and bottom ones from its styles.
	margins = {f"margin-{side}": "0mm" for side in ("left", "right")}
	# A number may have a slash in it, and a file name may not.
	frappe.local.response.filename = f"{number.replace('/', '-')}.pdf"
	frappe.local.response.filecontent = get_pdf(html, {"page-size": "A4", **margins})
	frappe.local.response.type = "pdf"
