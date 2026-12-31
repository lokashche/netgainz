# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Giving invoices and credit notes already made the owner's new numbers, if they ask.

Setting a format never does this: documents already made keep their numbers. When the
owner wants the old ones to match, they are shown every change first and must accept it.

Only the number changes. Dates, amounts, tax, payments and ledger entries stay as they are
and follow the document to its new number, and it keeps the earlier one, because the
customer may hold a copy that says so.
"""

import re

import frappe
from frappe.model.rename_doc import (
	get_link_fields,
	rename_dynamic_links,
	rename_parent_and_child,
	rename_versions,
	update_attachments,
	update_link_field_values,
)
from frappe.utils import cint, flt, formatdate, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import period_lock
from netgainz.net_gainz.operations import numbering
from netgainz.net_gainz.operations.bookings import _company_or_throw
from netgainz.net_gainz.operations.numbering import CREDIT_NOTE, INVOICE
from netgainz.net_gainz.operations.once import once

DOCUMENTS = (INVOICE, CREDIT_NOTE)
# At one time, so that it is finished before the screen stops waiting.
MOST = 300
# Where the books name an invoice. None may be left with a number that is gone.
POINT_AT_IT = (
	("GL Entry", "voucher_no"),
	("GL Entry", "against_voucher"),
	("Payment Ledger Entry", "voucher_no"),
	("Payment Ledger Entry", "against_voucher_no"),
	("Stock Ledger Entry", "voucher_no"),
	("Payment Entry Reference", "reference_name"),
	("Journal Entry Account", "reference_name"),
	("Sales Invoice", "return_against"),
)


def ensure_earlier_number() -> None:
	"""Add ``Sales Invoice.earlier_number``. Idempotent; run on install and by patch."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Sales Invoice": [
				{
					"fieldname": "earlier_number",
					"label": "Earlier Number",
					# Not Data: the table is near the most that MariaDB allows in one row.
					"fieldtype": "Small Text",
					"insert_after": "naming_series",
					"read_only": 1,
					"no_copy": 1,
				}
			]
		},
		update=True,
	)


# --------------------------------------------------------------------------- #
# what would change
# --------------------------------------------------------------------------- #
def _year_start():
	day, begins = getdate(today()), numbering._year_begins()
	return getdate(f"{day.year if day.month >= begins else day.year - 1}-{begins:02d}-01")


def _period_start(restart):
	"""The first day of the period being numbered now, never before this financial year."""
	day, year = getdate(today()), _year_start()
	month = {"Month": day.month, "Quarter": day.month - (day.month - 1) % 3, "Calendar year": 1}.get(restart)
	return max(year, getdate(f"{day.year}-{month:02d}-01")) if month else year


def _made(document, start, lock=False) -> list[frappe._dict]:
	"""Every one dated ``start`` or later, oldest first. Opening balances are numbered apart."""
	has = [f for f in ("irn", "ewaybill") if frappe.db.has_column("Sales Invoice", f)]
	return frappe.db.sql(
		f"""SELECT {", ".join(["name", "posting_date", "customer_name", "grand_total", "earlier_number", *has])}
		FROM `tabSales Invoice`
		WHERE is_return = %s AND IFNULL(is_opening, 'No') != 'Yes' AND posting_date >= %s
		ORDER BY posting_date, creation, name {"FOR UPDATE" if lock else ""}""",
		(int(document == CREDIT_NOTE), start),
		as_dict=True,
	)


def _count_in(how, name, day, begins) -> int | None:
	"""The count in ``name`` if it is written the owner's way, else None."""
	before, after = (re.escape(numbering._dated(how.get(k) or "", day, begins)) for k in ("prefix", "suffix"))
	found = re.fullmatch(f"{before}([0-9]+){after}", name)
	count = cint(found[1]) if found else 0
	return count if count and numbering._write(how, count, day, begins) == name else None


def waiting(document) -> int:
	"""How many from this financial year have a number that is not in the owner's format."""
	how = numbering._saved(document) if document in DOCUMENTS else None
	if not how:
		return 0
	begins = numbering._year_begins()
	return sum(_count_in(how, r.name, r.posting_date, begins) is None for r in _made(document, _year_start()))


def _plan(document, start=None, first=None, lock=False) -> frappe._dict:
	how = numbering._saved(document) if document in DOCUMENTS else None
	if not how:
		frappe.throw("Save the number format first.")
	begins, year = numbering._year_begins(), _year_start()
	start = getdate(start) if start else _period_start(how.restart)
	if start < year:
		frappe.throw(
			f"Only this financial year can be renumbered. Select {formatdate(year, 'd MMM yyyy')} or later."
		)
	noun = document.lower()
	rows = _made(document, start, lock)
	counters = [numbering._counter(document, how, r.posting_date, begins) for r in rows]
	if first in (None, ""):
		first = _first(document, how, rows, counters, begins) if rows else 1
	first = cint(first)
	if first < 1:
		frappe.throw("Enter a first number of 1 or more.")
	last: dict[str, int] = {}
	for row, counter in zip(rows, counters, strict=True):
		last[counter] = last.get(counter, first - 1 if counter == counters[0] else 0) + 1
		row.new = numbering._write(how, last[counter], row.posting_date, begins)
		if len(row.new) > numbering.LONGEST:
			frappe.throw(
				f"{row.new} has {len(row.new)} characters. GST allows {numbering.LONGEST}. "
				"Use a lower first number."
			)
	changes = [r for r in rows if r.new != r.name]
	if len(changes) > MOST:
		frappe.throw(f"Up to {MOST} {noun}s can be renumbered at one time. Select a later date.")
	fixed = next((r.name for r in changes if r.get("irn") or r.get("ewaybill")), None)
	if fixed:
		frappe.throw(
			f"{document} {fixed} has an e-invoice or e-way bill, so its number cannot be changed. "
			"Select a later date."
		)
	if changes and period_lock.is_period_locked(changes[0].posting_date, _company_or_throw()):
		closed = formatdate(changes[0].posting_date, "d MMM yyyy")
		frappe.throw(f"The accounts are closed for {closed}. Select a later date.")
	names = [r.name for r in rows]
	taken = frappe.get_all(
		"Sales Invoice", {"name": ["in", [r.new for r in changes] or [""]]}, pluck="name", order_by="name"
	)
	taken = [n for n in taken if n not in names]
	if taken:
		frappe.throw(
			f"Number {taken[0]} is already used outside these {noun}s. Select an earlier date or a higher first number."
		)
	return frappe._dict(start=start, first=first, changes=changes, last=last, how=how)


def _first(document, how, rows, counters, begins) -> int:
	"""Where the owner's own numbering starts: at the lowest number already given in it, or
	at the next number they have set."""
	given = [
		_count_in(how, r.name, r.posting_date, begins)
		for r, c in zip(rows, counters, strict=True)
		if c == counters[0]
	]
	if any(given):
		return min(n for n in given if n)
	now = numbering._counter(document, how, getdate(today()), begins)
	return numbering._count(now) + 1 if counters[0] == now else 1


@frappe.whitelist()
def preview(document, start=None, first=None) -> dict:
	"""Owner: each number that would change and what it would become. Changes nothing."""
	permissions.require_role(permissions.GYM_OWNER)
	plan = _plan(document, start, first)
	month = getdate(today()).replace(day=1)
	return {
		"start": str(plan.start),
		"earliest": str(_year_start()),
		"first": plan.first,
		# A GST return for these months may have been filed with the numbers they have now.
		"earlier_months": sum(r.posting_date < month for r in plan.changes),
		"changes": [
			{
				"old": r.name,
				"new": r.new,
				"date": str(r.posting_date),
				"customer_name": r.customer_name,
				"total": abs(flt(r.grand_total, 2)),
			}
			for r in plan.changes
		],
	}


# --------------------------------------------------------------------------- #
# changing them
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
@once
def renumber(document, start, first, changes, accepted=0) -> dict:
	"""Owner: do what ``preview`` showed. ``changes`` is how many it showed, and
	``accepted`` that the owner agreed to it. All of them change, or none."""
	permissions.require_role(permissions.GYM_OWNER)
	if not cint(accepted):
		frappe.throw("Confirm that you want to change these numbers.")
	save_point = "renumber"
	frappe.db.savepoint(save_point)
	try:
		# A sale being saved now holds its counter, and waits for this one or is seen by it.
		frappe.db.sql("SELECT name FROM `tabSeries` WHERE name LIKE %s FOR UPDATE", f"NetGainz {document} %")
		plan = _plan(document, start, first, lock=True)
		if not plan.changes or len(plan.changes) != cint(changes):
			frappe.throw(f"The {document.lower()}s have changed since this list was made. Check it again.")
		_rename({r.name: r.new for r in plan.changes})
		for r in plan.changes:
			earlier = ", ".join(n for n in (r.earlier_number, r.name) if n)
			frappe.db.set_value("Sales Invoice", r.new, "earlier_number", earlier, update_modified=False)
			# Who did it, and when.
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Edit",
					"reference_doctype": "Sales Invoice",
					"reference_name": r.new,
					"content": f"Renumbered from {r.name} to {r.new}",
				}
			).insert(ignore_permissions=True)
		_reword({r.name: r.new for r in plan.changes})
		for counter, count in plan.last.items():
			numbering._set_count(counter, count)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"renumbered": len(plan.changes), "format": numbering._shown(document)}


def _rename(numbers) -> None:
	"""Each old number to its new one. One that another still has is waited for."""
	# Frappe remembers which tables point at an invoice, and what it remembers can be old.
	frappe.cache.delete_keys("dynamic_link_map")
	frappe.local.dynamic_link_map = None
	left = dict(numbers)
	while left:
		free = [old for old, new in left.items() if new not in left]
		if not free:
			# They trade numbers among themselves: one steps aside.
			old = next(iter(left))
			aside = f"renumbering-{frappe.generate_hash(length=10)}"
			_to(old, aside)
			left[aside] = left.pop(old)
		for old in free:
			_to(old, left.pop(old))
	gone = list(set(numbers) - set(numbers.values()))
	for doctype, field in POINT_AT_IT:
		if gone and frappe.db.exists(doctype, {field: ["in", gone]}):
			frappe.throw("The accounts could not be moved to the new numbers. No changes were saved.")
	frappe.clear_cache()
	frappe.enqueue(
		"frappe.utils.global_search.rebuild_for_doctype", doctype="Sales Invoice", enqueue_after_commit=True
	)


def _to(old, new) -> None:
	"""The steps of ``frappe.rename_doc``, which also empties every cache each time and so
	takes minutes for a few hundred invoices."""
	doctype = "Sales Invoice"
	rename_parent_and_child(doctype, old, new, frappe.get_meta(doctype))
	update_link_field_values(get_link_fields(doctype), old, new, doctype)
	rename_dynamic_links(doctype, old, new)
	update_attachments(doctype, old, new)
	rename_versions(doctype, old, new)


def _reword(numbers) -> None:
	"""Payments and ledger entries also name the document in their remarks, and a bank
	payment that nobody gave a reference carries its number as one."""
	new = list(numbers.values())
	paid = frappe.get_all(
		"Payment Entry Reference",
		{"reference_doctype": "Sales Invoice", "reference_name": ["in", new]},
		pluck="parent",
	)
	journals = frappe.get_all(
		"Journal Entry Account",
		{"reference_type": "Sales Invoice", "reference_name": ["in", new]},
		pluck="parent",
	)
	entries = list({*new, *paid, *journals})
	words = "|".join(re.escape(n) for n in sorted(numbers, key=len, reverse=True))
	old = re.compile(rf"(?<![\w/-])(?:{words})(?![\w/-])")
	for doctype, key, within, fields in (
		("Payment Entry", "name", paid, ("remarks", "reference_no")),
		("Journal Entry", "name", journals, ("remark", "user_remark")),
		("Journal Entry Account", "parent", journals, ("user_remark",)),
		("GL Entry", "voucher_no", entries, ("remarks",)),
		("Payment Ledger Entry", "voucher_no", entries, ("remarks",)),
	):
		for row in frappe.get_all(
			doctype, {key: ["in", within or [""]]}, ["name", *fields], limit_page_length=0
		):
			said = {f: old.sub(lambda m: numbers[m[0]], row[f]) for f in fields if row[f]}
			said = {f: text for f, text in said.items() if text != row[f]}
			if said:
				frappe.db.set_value(doctype, row.name, said, update_modified=False)
