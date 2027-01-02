# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Prices given before a sale, and sales left half entered.

* An **estimate** is numbered and sent to the customer. It can be changed as often as they
  ask, and becomes an order or an invoice, with last changes, when they agree.
* A **draft** is a form somebody left. It has no number and nobody else is sent it.

Neither holds stock or enters the accounts. The total on an estimate is still the books'
own: the sale is entered, read and undone, so the invoice made from it says the same.
"""

import re

import frappe
from frappe.utils import cint, flt, getdate, now_datetime, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, branch, stock_setup
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.doctype.customer_estimate.customer_estimate import CLOSED, CONVERTED, DRAFT, OPEN
from netgainz.net_gainz.operations import business, goods, numbering, orders, paper, payments
from netgainz.net_gainz.operations.once import once

DOCTYPE = "Customer Estimate"
KINDS = ("Invoice", "Order", "Estimate")
PLACE = ("line", "city", "pincode")


def _locked(name):
	"""The estimate or draft, held until this request ends; None if it is gone."""
	if not name or not frappe.db.sql(f"SELECT name FROM `tab{DOCTYPE}` WHERE name = %s FOR UPDATE", name):
		return None
	branch_mod.assert_can_see(DOCTYPE, name)
	return frappe.get_doc(DOCTYPE, name, for_update=True)


def _found(name):
	doc = _locked(name)
	if not doc:
		frappe.throw("Estimate not found.")
	return doc


def _rows(lines) -> list[dict]:
	"""With the item's details as they are now: an estimate already given must not change
	when the item does."""
	return [
		{
			"goods_item": line.goods.name,
			"qty": line.qty,
			"rate": line.rate,
			"unit": line.goods.unit,
			"hsn_code": line.goods.gst_hsn_code,
			"gst_rate": line.goods.gst_rate,
		}
		for line in lines
	]


# --------------------------------------------------------------------------- #
# drafts
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
def save_draft(
	draft,
	kind,
	items,
	customer_name=None,
	discount=0,
	discount_by=None,
	promised_on=None,
	valid_until=None,
	estimate=None,
	delivery=None,
) -> dict:
	"""Keep a sale that is not finished. The form names its own ``draft``, so saving it
	again replaces it. ``estimate`` is the one the sale was started from."""
	permissions.require_role(*permissions.SELLERS)
	if kind not in KINDS or not re.fullmatch(r"[a-z0-9]{8,40}", draft or ""):
		frappe.throw("The draft could not be saved.")
	doc = _locked(draft)
	if doc and doc.status != DRAFT:
		frappe.throw("This draft has already been saved as an estimate.")
	rows = [
		{"goods_item": row.get("goods_item"), "qty": flt(row.get("qty"), 3), "rate": flt(row.get("rate"), 2)}
		for row in (frappe.parse_json(items) if isinstance(items, str) else items) or []
		if flt(row.get("qty")) > 0 and frappe.db.exists("Goods Item", row.get("goods_item"))
	]
	if not rows:
		frappe.throw("Add at least one item.")
	known = (
		frappe.db.exists(DOCTYPE, {"name": estimate, "status": ["in", [OPEN, CLOSED]]}) if estimate else None
	)
	place = (frappe.parse_json(delivery) if isinstance(delivery, str) else delivery) or {}
	values = {
		"status": DRAFT,
		"kind": kind,
		"source_estimate": known,
		"customer_name": " ".join((customer_name or "").split())[:140],
		"estimate_date": getdate(today()),
		"discount": max(0.0, flt(discount, 2)),
		"discount_by": (discount_by or "")[:20],
		"promised_on": promised_on or None,
		"valid_until": valid_until or None,
		**{f"delivery_{k}": str(place.get(k) or "").strip()[:140] for k in PLACE},
	}
	if doc:
		doc.update(values)
		doc.set("items", rows)
		doc.save(ignore_permissions=True)
	else:
		company = orders._company_or_throw()
		doc = frappe.get_doc(
			{"doctype": DOCTYPE, **values, "branch": branch.ensure_default_branch(company), "items": rows}
		)
		doc.insert(ignore_permissions=True, set_name=draft)
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def discard_draft(draft) -> dict:
	permissions.require_role(*permissions.SELLERS)
	doc = _locked(draft)
	if doc and doc.status == DRAFT:
		doc.delete(ignore_permissions=True, delete_permanently=True)
	return {"discarded": draft}


def used(name, order=None) -> None:
	"""The sale started from this draft or estimate is made: the draft goes, and the
	estimate says which ``order`` it became, once."""
	doc = _locked(name)
	if doc and doc.status == DRAFT:
		name = doc.source_estimate
		doc.delete(ignore_permissions=True, delete_permanently=True)
		doc = _locked(name)
	if not doc or not order:
		return
	if doc.status == CONVERTED:
		frappe.throw(f"Estimate {doc.number} has already been converted.")
	doc.update({"status": CONVERTED, "converted_to": order, "converted_on": getdate(today())})
	doc.save(ignore_permissions=True)


# --------------------------------------------------------------------------- #
# estimates
# --------------------------------------------------------------------------- #
def _priced(company, customer, lines, discount) -> dict:
	"""What the books make of this sale: it is entered, read and undone."""
	stock_setup.ensure(company)
	messages = len(frappe.local.message_log)
	save_point = "estimate_price"
	frappe.db.savepoint(save_point)
	try:
		so = orders._sales_order(company, customer, lines, discount, getdate(today()))
		so.insert()
		taxes: dict[str, float] = {}
		for t in so.taxes:
			if flt(t.tax_amount):
				label = next(
					(k for k in ("CGST", "SGST", "IGST") if k in t.account_head.upper()), t.description
				)
				taxes[label] = flt(taxes.get(label, 0.0) + flt(t.tax_amount), 2)
		out = {
			"net_total": flt(so.net_total, 2),
			"grand_total": flt(so.grand_total, 2),
			"taxes": frappe.as_json([{"label": k, "amount": taxes[k]} for k in sorted(taxes)], indent=None),
			# Whose, and where, as of now. A changed address is a new record.
			"customer_address": so.customer_address,
			"customer_gstin": frappe.db.get_value("Customer", customer, "gstin"),
			"company_address": so.company_address,
			"company_gstin": frappe.db.get_value("Company", company, "gstin"),
		}
	finally:
		frappe.db.rollback(save_point=save_point)
	del frappe.local.message_log[messages:]
	return out


@frappe.whitelist(methods=["POST"])
@once
def save_estimate(
	customer_name, items, discount=0, valid_until=None, phone=None, estimate=None, source=None
) -> dict:
	"""Give a customer a price, or with ``estimate`` change one already given: it keeps its
	number. ``source`` is the draft it was started as."""
	company = orders._ready()
	customer_name = " ".join((customer_name or "").split())
	if not customer_name or customer_name.lower() == orders.WALK_IN.lower():
		frappe.throw("Select a customer for this estimate.")
	if valid_until and getdate(valid_until) < getdate(today()):
		frappe.throw("The valid until date cannot be in the past.")
	lines, discount = orders._lines(items, discount)

	save_point = "save_estimate"
	frappe.db.savepoint(save_point)
	try:
		doc = _found(estimate) if estimate else frappe.new_doc(DOCTYPE)
		if doc.status == CONVERTED:
			frappe.throw(f"Estimate {doc.number} has already been converted, so it cannot be changed.")
		if estimate and doc.status == DRAFT:
			frappe.throw("Estimate not found.")
		with billing._as_engine():
			customer = orders._customer(customer_name, (phone or "").strip() or None)
			priced = _priced(company, customer, lines, discount)
		if estimate:
			doc.update({"revision": cint(doc.revision) + 1, "revised_on": getdate(today())})
		else:
			doc.update(
				{
					"number": numbering.take(numbering.ESTIMATE),
					"kind": "Estimate",
					"estimate_date": getdate(today()),
					"branch": branch.ensure_default_branch(company),
				}
			)
		doc.update(
			{
				"status": OPEN,
				"customer": customer,
				"customer_name": customer_name,
				"phone": phone or frappe.db.get_value("Customer", customer, "mobile_no"),
				"valid_until": valid_until or None,
				"discount": discount,
				"given_at": now_datetime(),
				**priced,
			}
		)
		doc.set("items", _rows(lines))
		doc.save(ignore_permissions=True)
		if source:
			used(source)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return get(doc.name)


@frappe.whitelist(methods=["POST"])
def close(estimate) -> dict:
	"""The customer said no, or it was a mistake. Changing it opens it again."""
	permissions.require_role(*permissions.SELLERS)
	doc = _found(estimate)
	if doc.status != OPEN:
		frappe.throw("Only an open estimate can be closed.")
	doc.status = CLOSED
	doc.save(ignore_permissions=True)
	return get(doc.name)


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def _expired(doc) -> bool:
	return doc.status == OPEN and bool(doc.valid_until) and getdate(doc.valid_until) < getdate(today())


@frappe.whitelist()
def get(name) -> dict:
	"""One estimate or draft, for its page and for filling in the form again."""
	permissions.require_role(*permissions.SEES_SALES)
	if not name or not frappe.db.exists(DOCTYPE, name):
		frappe.throw("This estimate or draft no longer exists.")
	branch_mod.assert_can_see(DOCTYPE, name)
	doc = frappe.get_doc(DOCTYPE, name)
	draft = doc.status == DRAFT
	about = {
		g.name: g
		for g in frappe.get_all(
			"Goods Item",
			filters={"name": ["in", [r.goods_item for r in doc.items]]},
			fields=["name", "goods_name", "unit", "photo", "gst_rate"],
			limit_page_length=0,
		)
	}
	return {
		"name": doc.name,
		"number": doc.number,
		"status": doc.status,
		"expired": _expired(doc),
		"kind": doc.kind,
		"source_estimate": doc.source_estimate,
		"customer": doc.customer,
		"customer_name": doc.customer_name or "",
		"phone": doc.phone,
		"date": str(doc.estimate_date),
		"valid_until": str(doc.valid_until) if doc.valid_until else None,
		"promised_on": str(doc.promised_on) if doc.promised_on else None,
		"delivery": {k: doc.get(f"delivery_{k}") or "" for k in PLACE}
		if any(doc.get(f"delivery_{k}") for k in PLACE)
		else None,
		"revision": cint(doc.revision),
		"revised_on": str(doc.revised_on) if doc.revised_on else None,
		"items": [
			{
				"goods_item": r.goods_item,
				"qty": r.qty,
				"rate": r.rate,
				"amount": r.amount,
				"unit": about[r.goods_item].unit if draft else r.unit,
				"photo": about[r.goods_item].photo,
				"gst": about[r.goods_item].gst_rate if draft else r.gst_rate,
				"hsn": r.hsn_code or "",
			}
			for r in doc.items
		],
		"discount": flt(doc.discount, 2),
		"discount_by": doc.discount_by or None,
		"gst": flt(flt(doc.grand_total) - flt(doc.net_total), 2),
		"total": flt(doc.grand_total, 2),
		"converted_to": orders._other(doc.converted_to) if doc.converted_to else None,
	}


def _listed(filters) -> list[dict]:
	rows = frappe.get_all(
		DOCTYPE,
		filters=branch_mod.filter_by_branch(filters, branch_mod.scope(None)),
		fields=[
			"name",
			"number",
			"status",
			"kind",
			"customer_name",
			"estimate_date",
			"valid_until",
			"grand_total",
			"discount",
			"converted_to",
			"modified",
		],
		order_by="modified desc",
		limit_page_length=200,
	)
	lines: dict[str, list] = {}
	for r in frappe.get_all(
		"Customer Order Item",
		filters={"parenttype": DOCTYPE, "parent": ["in", [e.name for e in rows] or [""]]},
		fields=["parent", "goods_item", "qty", "amount"],
		order_by="idx asc",
		limit_page_length=0,
	):
		lines.setdefault(r.parent, []).append(r)
	return [
		{
			"name": e.name,
			"number": e.number,
			"status": e.status,
			"expired": _expired(e),
			"kind": e.kind,
			"customer_name": e.customer_name or "",
			"date": str(e.estimate_date),
			"valid_until": str(e.valid_until) if e.valid_until else None,
			# A draft is not priced by the books: its items, less the discount, before GST.
			"total": flt(e.grand_total, 2)
			if e.number
			else flt(sum(flt(r.amount) for r in lines.get(e.name, [])) - flt(e.discount), 2),
			"converted_to": e.converted_to,
			"items_text": ", ".join(f"{flt(r.qty):g} x {r.goods_item}" for r in lines.get(e.name, [])),
		}
		for e in rows
	]


@frappe.whitelist()
def list_estimates() -> list[dict]:
	"""The latest first; the screen puts the open ones above the rest."""
	permissions.require_role(*permissions.SEES_SALES)
	return _listed({"status": ["!=", DRAFT]})


@frappe.whitelist()
def drafts(kind) -> list[dict]:
	"""Sales begun and left, for whoever can finish them."""
	permissions.require_role(*permissions.SEES_SALES)
	return _listed({"status": DRAFT, "kind": kind})


# --------------------------------------------------------------------------- #
# the paper
# --------------------------------------------------------------------------- #
def _paper(name) -> dict:
	from netgainz.net_gainz.operations import bills

	permissions.require_role(*permissions.SEES_SALES)
	e = frappe._dict(get(name))
	if e.status == DRAFT:
		frappe.throw("Save the estimate first.")
	company = orders._company_or_throw()
	given = frappe.db.get_value(
		DOCTYPE,
		name,
		[
			"taxes",
			"customer_address",
			"customer_gstin",
			"company_address",
			"company_gstin",
			"given_at",
			"creation",
		],
		as_dict=True,
	)
	subtotal = flt(sum(flt(i["amount"]) for i in e["items"]), 2)
	return {
		"estimate": True,
		"title": "Estimate",
		**business.on_bill(company, e.number, 0.0, given.given_at or given.creation),
		"number": e.number,
		"date": paper.day(e.date),
		"revision": e.revision,
		"revised_on": paper.day(e.revised_on) if e.revised_on else None,
		"valid_until": paper.day(e.valid_until) if e.valid_until else None,
		"seller": {
			"name": company,
			"lines": bills._address_lines(given.company_address),
			"gstin": given.company_gstin,
		},
		"buyer": {
			"name": e.customer_name,
			"lines": bills._address_lines(given.customer_address, bool(given.company_gstin)),
			"gstin": given.customer_gstin,
			"phone": e.phone,
		},
		"registered": bool(given.company_gstin),
		"lines": [
			{
				"name": i["goods_item"],
				"hsn": i["hsn"],
				"qty": f"{flt(i['qty']):g}",
				"unit": i["unit"],
				"rate": flt(i["rate"], 2),
				"gst": flt(i["gst"]),
				"total": flt(i["amount"], 2),
			}
			for i in e["items"]
		],
		"subtotal": subtotal,
		"discount": e.discount,
		"discount_pct": bills._whole_percent(e.discount, subtotal),
		"taxable": flt(e.total - e.gst, 2),
		"taxes": frappe.parse_json(given.taxes or "[]"),
		"total": e.total,
		"words": payments.in_words(e.total),
	}


def _render(name) -> tuple[str, str]:
	estimate = _paper(name)
	return estimate["number"], paper.draw(estimate)


@frappe.whitelist()
def html(name) -> str:
	"""The estimate as a page, for showing and printing."""
	return _render(name)[1]


@frappe.whitelist()
def pdf(name):
	"""The same as an A4 PDF file."""
	from netgainz.net_gainz.operations import bills

	bills.send_pdf(*_render(name))
