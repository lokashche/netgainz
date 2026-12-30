# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Billing: record a sale, take the money, hand over a GST tax invoice.

A bill is a Customer Order made and delivered in one step, so a counter sale and an
order promised for next week share one record, one set of books and one invoice. The
invoice is drawn once, in ``templates/bill.html``, and shown, printed and sent from it.
"""

import frappe
from frappe.query_builder.functions import Max
from frappe.utils import add_days, cint, flt, formatdate, get_first_day, getdate, money_in_words, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.doctype.customer_order.customer_order import DELIVERED
from netgainz.net_gainz.operations import business, orders, returns
from netgainz.net_gainz.operations.bookings import EPSILON, _payment_mode
from netgainz.net_gainz.operations.once import once

SHOWN = 100


def _desk():
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)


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
):
	"""Record a sale and raise its invoice. ``paid`` is what the customer gave now;
	``paid_in_full`` leaves working that out, to the paisa, to the books. ``use_credit``
	sets the credit this customer holds against the bill first."""
	save_point = "bill"
	frappe.db.savepoint(save_point)
	try:
		order = orders.create_order(
			customer_name, items, phone=phone, gstin=gstin, address=address, discount=discount
		)
		if cint(use_credit) and customer_name != orders.WALK_IN:
			return _bill_on_credit(order, flt(paid, 2), payment_mode, cint(paid_in_full))
		paid = order["balance"] if cint(paid_in_full) else flt(paid, 2)
		if customer_name == orders.WALK_IN and paid < order["balance"] - EPSILON:
			frappe.throw("Who will pay the rest? Type the customer's name to let them pay later.")
		return orders.deliver(order["name"], paid, payment_mode)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise


def _bill_on_credit(order, paid, payment_mode, in_full) -> dict:
	company = orders._ready()
	returns._lock_customer(order["customer"])
	bill = orders.deliver(order["name"], 0, payment_mode)
	messages = len(frappe.local.message_log)
	returns.spend(bill["bill_no"], company)
	del frappe.local.message_log[messages:]
	left = flt(frappe.db.get_value("Sales Invoice", bill["bill_no"], "outstanding_amount"), 2)
	if in_full:
		paid = left
	if paid > left + EPSILON:
		frappe.throw(f"Only {left:,.2f} is left to pay after their credit.")
	if paid > EPSILON:
		center = frappe.db.get_value("Sales Invoice", bill["bill_no"], "cost_center")
		with billing._as_engine():
			orders._take("Sales Invoice", bill["bill_no"], paid, _payment_mode(payment_mode), center, company)
	return orders.get_order(order["name"])


@frappe.whitelist(methods=["POST"])
@once
def collect(order, amount, payment_mode="Cash") -> dict:
	"""Take money still owed on a bill."""
	company = orders._ready()
	doc = orders._locked(order)
	if not doc.sales_invoice:
		frappe.throw("Make the bill first, then collect on it.")
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("How much was collected? It must be more than zero.")
	payment_mode = _payment_mode(payment_mode)
	si = frappe.db.get_value(
		"Sales Invoice",
		doc.sales_invoice,
		["outstanding_amount", "cost_center"],
		as_dict=True,
		for_update=True,
	)
	if amount > flt(si.outstanding_amount, 2) + EPSILON:
		frappe.throw(f"Only {flt(si.outstanding_amount):,.2f} is left to pay on this bill.")
	with billing._as_engine():
		orders._take("Sales Invoice", doc.sales_invoice, amount, payment_mode, si.cost_center, company)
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
	due = {}
	if rows:
		due = {
			si.name: flt(si.outstanding_amount, 2)
			for si in frappe.get_all(
				"Sales Invoice",
				filters={"name": ["in", [r.sales_invoice for r in rows]]},
				fields=["name", "outstanding_amount"],
				limit_page_length=0,
			)
		}
	back = returns.returned_on([r.sales_invoice for r in rows])
	for r in rows:
		r.balance = due.get(r.sales_invoice, 0.0)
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
		"total": flt(r.get("billed") if r.get("cancelled") else r.grand_total),
		"balance": r.balance,
		"cancelled": bool(r.get("cancelled")),
		"returned": flt(r.get("returned")),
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
	owing = [r for r in rows if r.balance > EPSILON]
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
		],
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
	"""What the New bill screen needs: GST rates this business bills, and known customers."""
	_desk()
	from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates

	customers = frappe.get_all(
		"Customer",
		filters={"disabled": 0},
		fields=["name", "customer_name", "mobile_no", "gstin"],
		order_by="customer_name asc",
		limit_page_length=0,
	)
	last = last_used("Sales Invoice", "customer")
	held = {
		c: returns.credit_of(c)
		for c in set(
			frappe.get_all(
				"Sales Invoice",
				filters={"docstatus": 1, "is_return": 1, "outstanding_amount": ["<", 0]},
				pluck="customer",
			)
		)
	}
	for c in customers:
		c.credit = held.get(c.name, 0.0)
		c.last = last.get(c.name)
	latest = frappe.get_all(
		"Goods Item",
		filters={"track_stock": 1},
		fields=["gst_rate", "gst_hsn_code"],
		order_by="creation desc",
		limit_page_length=1,
	)
	return {
		"gst_rates": billable_tax_rates(),
		"customers": customers,
		# New goods are usually of the same kind as the last ones; work and transport are not.
		"new_item": latest[0] if latest else {"gst_rate": 18, "gst_hsn_code": ""},
	}


# --------------------------------------------------------------------------- #
# the invoice itself
# --------------------------------------------------------------------------- #
def _address_lines(name) -> list[str]:
	if not name:
		return []
	a = frappe.db.get_value(
		"Address", name, ["address_line1", "address_line2", "city", "state", "pincode"], as_dict=True
	)
	place = " ".join(p for p in (a.city, a.pincode) if p)
	return [p for p in (a.address_line1, a.address_line2, ", ".join(x for x in (place, a.state) if x)) if p]


def _bill(order, note=None) -> dict:
	"""Everything printed on the invoice, read from the books; or on one of its credit notes."""
	_desk()
	if not order or not frappe.db.exists("Customer Order", order):
		frappe.throw("That bill does not exist.")
	branch_mod.assert_can_see("Customer Order", order)
	doc = frappe.get_doc("Customer Order", order)
	if not doc.sales_invoice:
		frappe.throw("This order has no bill yet. It is made when the goods are delivered.")
	if note and note not in [n.name for n in returns.notes_on([doc.sales_invoice])]:
		frappe.throw("That credit note is not for this bill.")
	si = frappe.get_doc("Sales Invoice", note or doc.sales_invoice)
	# A credit note is minus everywhere in the books, and plain figures on paper.
	sign = -1 if note else 1
	company = frappe.db.get_value("Company", si.company, ["gstin", "phone_no", "email"], as_dict=True)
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
	registered = bool(company.gstin)
	total = sign * flt(si.grand_total, 2)
	back = 0.0 if note else returns.returned_on([si.name]).get(si.name, 0.0)
	balance = 0.0 if note else flt(si.outstanding_amount, 2)
	cancelled = bool(back) and total - back <= returns.PAISE
	return {
		"title": "Credit Note" if note else "Tax Invoice" if registered else "Bill",
		"against": frappe._dict(number=doc.sales_invoice, date=formatdate(doc.delivered_on, "d MMM yyyy"))
		if note
		else None,
		"given_back": returns.given_back(note) if note else 0.0,
		"held": returns.kept_on(note) if note else 0.0,
		**business.on_bill(si.company, si.name, 0.0 if cancelled else balance),
		"number": si.name,
		"date": formatdate(si.posting_date, "d MMM yyyy"),
		"seller": {
			"name": si.company,
			"lines": _address_lines(si.get("company_address")),
			"gstin": company.gstin,
			"contact": " · ".join(x for x in (company.phone_no, company.email) if x),
		},
		"buyer": {
			"name": doc.customer_name,
			"lines": _address_lines(si.customer_address),
			"gstin": si.get("billing_address_gstin"),
			"phone": doc.phone,
		},
		"place_of_supply": (si.get("place_of_supply") or "").split("-", 1)[-1] if registered else "",
		"lines": lines,
		"registered": registered,
		"subtotal": sign * flt(si.total, 2),
		"discount": sign * flt(si.discount_amount, 2),
		"discount_pct": _whole_percent(si.discount_amount, si.total),
		"taxable": sign * flt(si.net_total, 2),
		"taxes": [{"label": k, "amount": taxes[k]} for k in sorted(taxes)],
		"total": total,
		"returned": back,
		"cancelled": cancelled,
		"paid": flt(total - back - balance, 2),
		"balance": balance,
		"words": money_in_words(total, "INR").replace("INR ", "Rupees ", 1),
	}


def _money(value) -> str:
	"""1234567.5 -> 12,34,567.50"""
	whole, paise = f"{abs(flt(value)):.2f}".split(".")
	head, tail = whole[:-3], whole[-3:]
	groups = []
	while head:
		groups.insert(0, head[-2:])
		head = head[:-2]
	return f"{'-' if flt(value) < 0 else ''}{','.join([*groups, tail])}.{paise}"


def _render(order, note=None) -> tuple[str, str]:
	bill = _bill(order, note)
	return bill["number"], frappe.render_template(
		"netgainz/templates/bill.html", {"b": bill, "money": _money}
	)


@frappe.whitelist()
def bill_html(order, note=None) -> str:
	"""The invoice, or a credit note on it, as a page for showing and printing."""
	return _render(order, note)[1]


@frappe.whitelist()
def bill_pdf(order, note=None):
	"""The same invoice as an A4 PDF file."""
	from frappe.utils.pdf import get_pdf

	number, html = _render(order, note)
	margins = {f"margin-{side}": "0mm" for side in ("top", "bottom", "left", "right")}
	frappe.local.response.filename = f"{number}.pdf"
	frappe.local.response.filecontent = get_pdf(html, {"page-size": "A4", **margins})
	frappe.local.response.type = "pdf"
