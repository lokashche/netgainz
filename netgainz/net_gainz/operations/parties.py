# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The people behind the bills: who owes, how much, and the owner's day at a glance.

A balance here is the sum of unpaid bills, never ERPNext's ledger balance: that one nets
off advances held for orders still to be delivered, and would not match the bills shown.
"""

import frappe
from frappe.utils import date_diff, flt, formatdate, get_first_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.doctype.customer_order.customer_order import CONFIRMED
from netgainz.net_gainz.operations import bills, goods, opening, orders, packs, payments, purchases, returns
from netgainz.net_gainz.operations.bookings import EPSILON, _payment_mode
from netgainz.net_gainz.operations.once import once

FEW = 4


def _by_customer(rows) -> list[dict]:
	"""One entry per customer from ``rows`` (newest first), who owes most first."""
	out: dict[str, dict] = {}
	for r in rows:
		c = out.setdefault(
			r.customer,
			{
				"name": r.customer,
				"customer_name": r.customer_name,
				"owed": 0.0,
				"billed": 0.0,
				"bills": 0,
				"last": None,
				"oldest_unpaid": None,
			},
		)
		if not r.get("opening"):
			c["bills"] += 1
			c["billed"] = flt(c["billed"] + flt(r.grand_total), 2)
			c["last"] = c["last"] or str(r.delivered_on)
		if r.balance > EPSILON:
			c["owed"] = flt(c["owed"] + r.balance, 2)
			c["oldest_unpaid"] = date_diff(today(), r.delivered_on)
	return sorted(out.values(), key=lambda c: (-c["owed"], c["customer_name"].lower()))


def _name_of(customer) -> str:
	return frappe.db.get_value("Customer", customer, "customer_name") or ""


def _is_walk_in(customer_name) -> bool:
	"""The two records shared by everyone who gave no saved name."""
	return customer_name.lower() in (orders.WALK_IN.lower(), packs.WALKIN_CUSTOMER_NAME.lower())


def _members() -> dict[str, frappe._dict]:
	"""Every member who can be billed, by their customer record."""
	return {
		m.customer: m
		for m in frappe.get_all(
			"Member",
			filters={"customer": ["is", "set"]},
			fields=["name", "customer", "full_name", "phone", "member_code", "branch"],
			limit_page_length=0,
		)
	}


def _saved() -> list[dict]:
	"""Everyone who can be picked by name. A gym member is on it once, as themselves, and
	a login limited to some branches does not see the members of the others."""
	mine, members = branch_mod.scope(None), _members()
	out = []
	for c in frappe.get_all(
		"Customer",
		filters={"disabled": 0},
		fields=["name", "customer_name", "mobile_no"],
		order_by="customer_name asc",
		limit_page_length=0,
	):
		m = members.get(c.name)
		if _is_walk_in(c.customer_name) or (m and mine is not None and m.branch not in mine):
			continue
		out.append(
			{
				"name": c.name,
				"customer_name": m.full_name if m else c.customer_name,
				"phone": (m and m.phone) or c.mobile_no,
				"member": m.name if m else None,
				"member_code": m.member_code if m else None,
			}
		)
	return out


@frappe.whitelist()
def people() -> list[dict]:
	"""The saved customers, for picking one while booking or selling."""
	bills._desk()
	return _saved()


def _sales(customer=None) -> list:
	"""Everything billed that this login may see, newest first, whichever part of the
	business billed it. Same shape as ``bills._billed``; what a cancellation gave back is
	taken off, and a bill it cancelled in full is left out."""
	filters = {"docstatus": 1, "company": orders._company_or_throw()}
	if customer:
		filters["customer"] = customer
	centers = branch_mod.scope_cost_centers(branch_mod.scope(None))
	if centers is not None:
		filters["cost_center"] = ["in", centers or [""]]
	rows = frappe.get_all(
		"Sales Invoice",
		filters=filters,
		fields=[
			"name",
			"customer",
			"customer_name",
			"posting_date as delivered_on",
			"grand_total",
			"outstanding_amount",
			"is_return",
			"return_against",
			"is_opening",
			"po_no",
			"po_date",
		],
		order_by="posting_date desc, creation desc",
		limit_page_length=0,
	)
	back: dict[str, float] = {}
	for r in rows:
		if r.is_return:
			back[r.return_against] = back.get(r.return_against, 0.0) + flt(r.grand_total)
	out = []
	for r in rows:
		r.opening = r.is_opening == "Yes"
		if r.opening:
			r.delivered_on = r.po_date or r.delivered_on
		r.balance = max(0.0, flt(r.outstanding_amount, 2))
		r.grand_total = flt(flt(r.grand_total) + back.get(r.name, 0.0), 2)
		if not r.is_return and (r.grand_total > EPSILON or r.balance > EPSILON):
			out.append(r)
	return sorted(out, key=lambda r: r.delivered_on, reverse=True)


def _origins(invoices) -> dict[str, dict]:
	"""What each bill was for, in words, and the screen that shows it."""
	if not invoices:
		return {}
	out = {}

	def look(doctype, fields, say, link="sales_invoice"):
		for r in frappe.get_all(
			doctype,
			filters={link: ["in", invoices]},
			fields=["name", f"{link} as bill", *fields],
			limit_page_length=0,
		):
			what, href = say(r)
			out[r.bill] = {"name": r.name, "what": what, "href": href}

	look("Customer Order", [], lambda r: (None, f"/bills/{r.name}"))
	look(
		"Facility Booking",
		["facility.facility_name as ground", "booking_date", "customer_name"],
		lambda r: (
			f"{r.ground}, {formatdate(r.booking_date, 'd MMM')} · {r.customer_name}",
			f"/bookings?date={r.booking_date}",
		),
	)
	look("Shop Sale", [], lambda r: ("Shop", None))
	look("Day Pass", ["guest_name"], lambda r: (f"Day pass · {r.guest_name}", None))
	look("Pack Purchase", ["session_pack"], lambda r: (r.session_pack, None))
	subscribed = {
		r.subscription: r.name
		for r in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", invoices], "subscription": ["is", "set"]},
			fields=["name", "subscription"],
		)
	}
	for field, bill_of in (("current_sales_invoice", None), ("subscription", subscribed)):
		for m in frappe.get_all(
			"Membership",
			filters={field: ["in", list(bill_of) if bill_of is not None else invoices]},
			fields=["name", "membership_plan", field],
			limit_page_length=0,
		):
			bill = bill_of[m[field]] if bill_of is not None else m[field]
			out[bill] = {"name": m.name, "what": m.membership_plan, "href": f"/subscriptions/{m.name}"}
	return out


@frappe.whitelist()
def customers() -> dict:
	"""Everyone sold to, who owes most first, then those saved but not billed yet."""
	bills._desk()
	rows = _by_customer(_sales())
	seen = {r["name"]: r for r in rows}
	for c in _saved():
		if c["name"] in seen:
			seen[c["name"]].update(c)
		else:
			rows.append({**c, "owed": 0.0, "billed": 0.0, "bills": 0, "last": None, "oldest_unpaid": None})
	return {"owed": flt(sum(r["owed"] for r in rows), 2), "customers": rows}


@frappe.whitelist()
def customer(name) -> dict:
	"""One customer: what they owe, their bills, and what is promised to them."""
	bills._desk()
	doc = _open(name)
	rows = _sales(name)
	origins = _origins([r.name for r in rows if not r.opening])
	for r in rows:
		if r.opening:
			origins[r.name] = {
				"what": opening.LABEL,
				"href": f"/opening/{r.name}",
				"bill_no": r.po_no or r.name,
			}
	waiting = [
		o for o in orders.list_orders()["orders"] if o["status"] == CONFIRMED and o["customer"] == name
	]
	return {
		**doc,
		"address": address_of("Customer", name),
		"walk_in": _is_walk_in(doc.customer_name),
		"owed": flt(sum(r.balance for r in rows), 2),
		"credit": returns.credit_of(name),
		"is_owner": goods.is_owner(),
		"billed": flt(sum(flt(r.grand_total) for r in rows if not r.opening), 2),
		"bills": [
			{
				"href": None,
				"what": None,
				**bills._line(frappe._dict(r, sales_invoice=r.name)),
				**origins.get(r.name, {}),
			}
			for r in rows
		],
		"adds_opening": opening.offered() and not doc.member and not _is_walk_in(doc.customer_name),
		"orders": waiting,
	}


def _open(name) -> frappe._dict:
	"""The customer's own record, if this login may see them."""
	doc = frappe.db.get_value("Customer", name, ["name", "customer_name", "gstin", "mobile_no"], as_dict=True)
	if not doc:
		frappe.throw("Customer not found.")
	m = frappe.db.get_value("Member", {"customer": name}, ["name", "full_name", "phone"], as_dict=True)
	if m:
		branch_mod.assert_can_see("Member", m.name)
		doc.update({"customer_name": m.full_name, "mobile_no": m.phone or doc.mobile_no})
	doc.member = m.name if m else None
	return doc


def address_of(doctype, name) -> dict:
	"""``{line, city, pincode}`` the next bill will carry, empty when none is saved."""
	saved = frappe.db.get_value(doctype, name, f"{doctype.lower()}_primary_address")
	a = saved and frappe.db.get_value("Address", saved, ["address_line1", "city", "pincode"], as_dict=True)
	return {"line": a.address_line1, "city": a.city, "pincode": a.pincode} if a else {}


@frappe.whitelist(methods=["POST"])
def save_party(
	kind, party_name, name=None, phone=None, gstin=None, line=None, city=None, pincode=None
) -> dict:
	"""Add a customer or a supplier, or correct one, so a bill only needs the name picked.
	Bills already made are not touched."""
	if kind == "supplier":
		permissions.require_role(*permissions.BUYERS)
	elif kind == "customer":
		permissions.require_role(*permissions.SELLERS)
	else:
		frappe.throw("Select customer or supplier.")
	doctype, label = kind.title(), f"{kind}_name"
	party_name = " ".join((party_name or "").split())
	if not party_name:
		frappe.throw("Enter a name.")
	if _is_walk_in(party_name) or (kind == "customer" and name and _is_walk_in(_name_of(name))):
		frappe.throw("Details cannot be saved for a walk-in customer. Enter the customer's name.")
	if kind == "customer" and name and frappe.db.exists("Member", {"customer": name}):
		frappe.throw(f"{party_name} is a member. Edit the details on the member page.")
	same = frappe.db.get_value(doctype, {label: party_name, "disabled": 0, "name": ["!=", name or ""]})
	if same:
		frappe.throw(f"{party_name} already exists.")
	if name and not frappe.db.exists(doctype, name):
		frappe.throw(f"{doctype} not found.")

	gstin = (gstin or "").replace(" ", "").upper()
	line, city, pincode = ((v or "").strip() for v in (line, city, pincode))
	state = _state(kind, gstin, pincode, city)
	if any((line, city, pincode)) and not all((line, city, pincode)):
		frappe.throw("Enter the address, city and PIN code, or leave all three blank.")
	if gstin and kind == "customer" and not line:
		frappe.throw("Enter the address, city and PIN code. They are required on an invoice with a GSTIN.")
	if pincode and state:
		orders._check_pincode(pincode, state)

	save_point = "save_party"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			if name:
				doc = frappe.get_doc(doctype, name)
			elif kind == "supplier":
				doc = frappe.get_doc("Supplier", purchases._supplier(party_name))
			else:
				doc = frappe.get_doc("Customer", orders._customer(party_name))
			doc.set(label, party_name)
			doc.update({"gstin": gstin, "gst_category": "Registered Regular" if gstin else "Unregistered"})
			doc.save()
			if line:
				orders.save_address(doc, line, city, pincode, state)
			elif doc.get(f"{kind}_primary_address"):
				orders.retire_address(doc.get(f"{kind}_primary_address"))
				doc.db_set(f"{kind}_primary_address", None, update_modified=False)
			doc.db_set("mobile_no", (phone or "").strip() or None, update_modified=False)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"name": doc.name, label: party_name}


def _state(kind, gstin, pincode, city="") -> str | None:
	"""Which state they are in: the GST number says, otherwise the PIN code."""
	from india_compliance.gst_india.constants import STATE_NUMBERS, STATE_PINCODE_MAPPING

	if gstin:
		state = next((s for s, number in STATE_NUMBERS.items() if number == gstin[:2]), None)
		if len(gstin) != 15 or not state:
			frappe.throw("Invalid GSTIN. It must have 15 characters and start with the state code.")
		return state
	if not pincode:
		return None
	if not (pincode.isdigit() and len(pincode) == 6):
		frappe.throw("Enter a 6-digit PIN code.")
	first = int(pincode[:3])
	states = [
		state
		for state, spans in STATE_PINCODE_MAPPING.items()
		if any(
			low <= first <= high for low, high in (spans if isinstance(spans[0], tuple | list) else (spans,))
		)
	]
	if not states:
		frappe.throw(f"PIN code {pincode} is not valid.")
	# Some PIN codes are shared by neighbours. Puducherry and Chandigarh are also the names of
	# their cities; otherwise the business's own state is the likelier one.
	named = city.lower().replace("pondicherry", "puducherry")
	if found := next((s for s in states if s.lower() in named), None):
		return found
	home = frappe.db.get_value("Company", orders._company_or_throw(), "gstin") or ""
	return next((s for s in states if STATE_NUMBERS.get(s) == home[:2]), states[0])


@frappe.whitelist(methods=["POST"])
@once
def collect(customer, amount, payment_mode="Cash", paid_on=None, reference=None) -> dict:
	"""Money from a customer, set against their oldest unpaid bill first."""
	company = orders._ready()
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw("Enter an amount greater than zero.")
	payment_mode = _payment_mode(payment_mode)
	paid_on, reference = payments.paid_day(paid_on, company), payments.reference_of(reference)
	if _is_walk_in(_open(customer).customer_name):
		frappe.throw("This walk-in record is shared. Receive the payment on the invoice or booking.")
	seen = [r.name for r in _sales(customer) if r.balance > EPSILON]
	rows = (
		frappe.db.sql(
			"""SELECT name, outstanding_amount, cost_center, subscription FROM `tabSales Invoice`
			WHERE name IN %s AND docstatus = 1 AND outstanding_amount > 0
			ORDER BY posting_date, creation FOR UPDATE""",
			(tuple(seen),),
			as_dict=True,
		)
		if seen
		else []
	)
	owed = flt(sum(flt(r.outstanding_amount) for r in rows), 2)
	if amount > owed + EPSILON:
		payments.too_much(owed)
	save_point = "collect_customer"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			for row in rows:
				part = min(amount, flt(row.outstanding_amount, 2))
				if part <= 0:
					break
				membership = billing._membership_for_invoice(row)
				if membership:
					# Its own way in, which also brings the member's status up to date.
					billing.record_payment(
						membership,
						part,
						payment_mode,
						paid_on,
						sales_invoice=row.name,
						reference_no=reference,
					)
				else:
					orders._take(
						"Sales Invoice",
						row.name,
						part,
						payment_mode,
						row.cost_center,
						company,
						paid_on,
						reference,
					)
				amount = flt(amount - part, 2)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"owed": flt(sum(r.balance for r in _sales(customer)), 2)}


def _received(since) -> float:
	"""Money customers actually handed over from ``since`` to today, advances included,
	less what was given back to them."""
	filters = {
		"docstatus": 1,
		"party_type": "Customer",
		"posting_date": ["between", [since, getdate(today())]],
	}
	centers = branch_mod.scope_cost_centers(branch_mod.scope(None))
	if centers is not None:
		filters["cost_center"] = ["in", centers or [""]]
	rows = frappe.get_all(
		"Payment Entry", filters=filters, fields=["payment_type", "paid_amount"], limit_page_length=0
	)
	return flt(sum(flt(r.paid_amount) * (-1 if r.payment_type == "Pay" else 1) for r in rows), 2)


def owing(rows=None) -> list[dict]:
	"""Customers with something still to pay today, who owes most first. ``rows`` are the
	invoices that stand, when they have been read already."""
	if rows is None:
		rows = [r for r in bills._billed() if not r.cancelled]
	return [c for c in _by_customer([*rows, *opening.unpaid()]) if c["owed"] > EPSILON]


def payable() -> list[dict]:
	"""Supplier bills with something still to pay, soonest due first."""
	return sorted(
		(b for b in map(purchases.line, purchases.bills_from()) if b["balance"] > EPSILON),
		key=lambda b: b["due_date"],
	)


@frappe.whitelist()
def home() -> dict:
	"""What the owner opens the phone to know: today, who owes, whom to pay, what goes out."""
	bills._desk()
	now = getdate(today())
	rows = [r for r in bills._billed() if not r.cancelled]
	owe = owing(rows)
	waiting = [o for o in orders.list_orders()["orders"] if o["status"] == CONFIRMED]
	sold = lambda since: flt(sum(flt(r.grand_total) for r in rows if r.delivered_on >= since), 2)  # noqa: E731
	out = {
		"business": orders._company_or_throw(),
		"today": {
			"sold": sold(now),
			"bills": sum(r.delivered_on == now for r in rows),
			"received": _received(now),
		},
		"month": {"sold": sold(get_first_day(now)), "received": _received(get_first_day(now))},
		"collect": {
			"amount": flt(sum(c["owed"] for c in owe), 2),
			"people": len(owe),
			"top": owe[:FEW],
		},
		"deliver": {"orders": len(waiting), "next": waiting[:FEW]},
		"pay": None,
		"is_owner": goods.is_owner(),
	}
	if permissions.has_role(*permissions.SEES_PROFIT):
		due = payable()
		out["pay"] = {"amount": flt(sum(b["balance"] for b in due), 2), "bills": len(due), "next": due[:FEW]}
	return out
