# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The numbers on invoices, credit notes, estimates and orders, the way the owner sets them.

A number is a prefix, a count and a suffix. The prefix and suffix may hold the date the
document carries: ``{FY}`` 26-27, ``{YYYY}`` 2026, ``{YY}`` 26, ``{MM}`` 12. The count
restarts as often as the owner says, and is kept for each period in Frappe's own Series
table, whose row stays locked until the document is saved, so no number is skipped.

A document nobody has set up keeps the numbering the engine gives it.
"""

import re

import frappe
from frappe.model.naming import getseries
from frappe.utils import add_months, cint, getdate, today

from netgainz.net_gainz import permissions

INVOICE, CREDIT_NOTE, ESTIMATE, ORDER = DOCUMENTS = ("Invoice", "Credit note", "Estimate", "Order")
RESTARTS = ("Never", "Month", "Quarter", "Financial year", "Calendar year")
# GST allows an invoice number 16 characters: letters, digits, dash and slash.
LONGEST = 16
SETTINGS = "Document Number"
FIELDS = ("prefix", "suffix", "digits", "leading_zeros", "restart")
_KEPT_IN = {
	INVOICE: ("Sales Invoice", "name"),
	CREDIT_NOTE: ("Sales Invoice", "name"),
	ESTIMATE: ("Customer Estimate", "number"),
	ORDER: ("Customer Order", "name"),
}
_NEW_ESTIMATES = frappe._dict(
	prefix="EST-{YY}-", suffix="", digits=4, leading_zeros=1, restart="Calendar year"
)


# --------------------------------------------------------------------------- #
# making a number
# --------------------------------------------------------------------------- #
def _year_begins() -> int:
	"""The month the financial year starts in: April, unless this business chose another."""
	start = frappe.db.get_value(
		"Fiscal Year",
		{"disabled": 0, "year_start_date": ["<=", today()], "year_end_date": [">=", today()]},
		"year_start_date",
	)
	return getdate(start).month if start else 4


def _dated(text, day, begins) -> str:
	first = day.year if day.month >= begins else day.year - 1
	financial = f"{first % 100:02d}" if begins == 1 else f"{first % 100:02d}-{(first + 1) % 100:02d}"
	for word, value in (
		("{FY}", financial),
		("{YYYY}", f"{day.year}"),
		("{YY}", f"{day.year % 100:02d}"),
		("{MM}", f"{day.month:02d}"),
	):
		text = text.replace(word, value)
	return text


def _write(how, count, day, begins) -> str:
	number = str(count).zfill(cint(how.digits)) if cint(how.leading_zeros) else str(count)
	return f"{_dated(how.prefix or '', day, begins)}{number}{_dated(how.suffix or '', day, begins)}"


def _period(restart, day, begins) -> str:
	if restart == "Month":
		return f"{day:%Y-%m}"
	if restart == "Quarter":
		return f"{day.year} Q{(day.month - 1) // 3 + 1}"
	if restart == "Financial year":
		return f"FY {day.year if day.month >= begins else day.year - 1}"
	if restart == "Calendar year":
		return f"{day.year}"
	return "always"


def _counter(document, how, day, begins) -> str:
	return f"NetGainz {document} {_period(how.restart, day, begins)}"


def _used(document, number) -> bool:
	doctype, field = _KEPT_IN[document]
	return bool(frappe.db.exists(doctype, {field: number}))


def _saved(document):
	"""What the owner set, or None."""
	return frappe.db.get_value(SETTINGS, document, FIELDS, as_dict=True)


def is_set(document) -> bool:
	return bool(_saved(document))


def take(document, day=None) -> str | None:
	"""The next number for ``document``, now used. None when its numbering is the engine's."""
	how = _saved(document) or (_NEW_ESTIMATES if document == ESTIMATE else None)
	if not how:
		return None
	day, begins = getdate(day or today()), _year_begins()
	counter = _counter(document, how, day, begins)
	while True:
		number = _write(how, cint(getseries(counter, 1)), day, begins)
		# One may be there already, from before the owner went back to an earlier format.
		if not _used(document, number):
			return number


def name_sales_invoice(doc, method=None) -> None:
	"""``autoname`` for Sales Invoice, whichever part of the business raises it."""
	number = take(CREDIT_NOTE if cint(doc.is_return) else INVOICE, doc.posting_date)
	if number:
		doc.name = number


# --------------------------------------------------------------------------- #
# setting it
# --------------------------------------------------------------------------- #
def _of_the_engine(document) -> tuple[frappe._dict, int]:
	"""The numbering in use while nobody has set one, in the same words, and its count."""
	doctype = _KEPT_IN[document][0]
	meta = frappe.get_meta(doctype)
	if document == ORDER:
		series = meta.autoname
	else:
		choices = [o for o in (meta.get_options("naming_series") or "").split("\n") if o.strip()]
		series = f"{choices[0] if choices else 'SINV-.YY.-'}.#####"
	words = {"YY": "{YY}", "YYYY": "{YYYY}", "MM": "{MM}"}
	parts = [p for p in series.split(".") if p]
	prefix = "".join(words.get(p, p) for p in parts if not p.startswith("#"))
	how = frappe._dict(
		prefix=prefix,
		suffix="",
		digits=next(len(p) for p in parts if p.startswith("#")),
		leading_zeros=1,
		restart="Month" if "{MM}" in prefix else "Calendar year" if "{Y" in prefix else "Never",
	)
	return how, _count(_dated(prefix, getdate(today()), _year_begins()))


def _count(counter) -> int:
	# Not get_value: Series is a bare table, and its rows have no "modified" to sort by.
	row = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE name = %s", counter)
	return cint(row[0][0]) if row else 0


def _set_count(counter, count) -> None:
	frappe.db.sql(
		"""INSERT INTO `tabSeries` (name, `current`) VALUES (%(name)s, %(count)s)
		ON DUPLICATE KEY UPDATE `current` = %(count)s""",
		{"name": counter, "count": count},
	)


def _shown(document) -> dict:
	from netgainz.net_gainz.operations import renumbering

	day, begins = getdate(today()), _year_begins()
	how = _saved(document)
	if how or document == ESTIMATE:
		how = how or _NEW_ESTIMATES
		count = _count(_counter(document, how, day, begins))
	else:
		how, count = _of_the_engine(document)
	return {
		"document": document,
		**{f: how.get(f) or ("" if f in ("prefix", "suffix") else 0) for f in FIELDS},
		"next": count + 1,
		"example": _write(how, count + 1, day, begins),
		"year_starts": begins,
		"waiting": renumbering.waiting(document),
	}


@frappe.whitelist()
def formats() -> list[dict]:
	"""Owner: how each document is numbered now, and the number the next one gets."""
	permissions.require_role(permissions.GYM_OWNER)
	return [_shown(document) for document in DOCUMENTS]


def _checked(document, how, count) -> None:
	begins, day = _year_begins(), getdate(today())
	number = _write(how, count, day, begins)
	if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/-]*", number, re.ASCII):
		frappe.throw(
			"Use only letters, numbers, - and / in the prefix and suffix, starting with a letter or number."
		)
	longest = _write(frappe._dict(how, leading_zeros=1), count, day, begins)
	if len(longest) > LONGEST:
		frappe.throw(
			f"{longest} has {len(longest)} characters. GST allows {LONGEST}. "
			"Shorten the prefix or suffix, or use fewer digits."
		)
	# The same count in two periods must not write the same number.
	seen: dict[str, str] = {}
	for ahead in range(36):
		then = getdate(add_months(day.replace(day=1), ahead))
		period = _period(how.restart, then, begins)
		if seen.setdefault(_write(how, 1, then, begins), period) != period:
			need = {
				"Month": "the month and the year",
				"Quarter": "the month and the year",
				"Financial year": "the financial year",
				"Calendar year": "the year",
			}[how.restart]
			frappe.throw(
				f"Add {need} to the prefix or suffix. Without it, two documents would get the same number "
				"when numbering restarts."
			)
	if _used(document, number):
		frappe.throw(f"Number {number} is already used. Enter a higher next number.")


def _apart(document, how) -> None:
	"""Invoices and credit notes are each numbered on their own, so they cannot look alike."""
	other = {INVOICE: CREDIT_NOTE, CREDIT_NOTE: INVOICE}.get(document)
	theirs = other and _saved(other)
	if theirs and all(
		(how.get(f) or "").lower() == (theirs.get(f) or "").lower() for f in ("prefix", "suffix")
	):
		frappe.throw(f"This format is already used for {other.lower()}s. Use a different prefix or suffix.")


@frappe.whitelist(methods=["POST"])
def save_format(
	document, prefix="", suffix="", digits=4, leading_zeros=1, restart="Financial year", next=1
) -> dict:
	"""Owner: number ``document`` this way from now on, ``next`` being the first. Documents
	already made keep their numbers, unless the owner then asks for ``renumbering``."""
	permissions.require_role(permissions.GYM_OWNER)
	if document not in DOCUMENTS:
		frappe.throw("Select a document.")
	if restart not in RESTARTS:
		frappe.throw("Select when numbering restarts.")
	how = frappe._dict(
		prefix="".join((prefix or "").split()),
		suffix="".join((suffix or "").split()),
		digits=cint(digits),
		leading_zeros=int(bool(cint(leading_zeros))),
		restart=restart,
	)
	count = cint(next)
	if not 1 <= how.digits <= 10:
		frappe.throw("The number can have 1 to 10 digits.")
	if count < 1:
		frappe.throw("Enter a next number of 1 or more.")
	_checked(document, how, count)
	_apart(document, how)
	doc = frappe.get_doc(SETTINGS, document) if _saved(document) else frappe.new_doc(SETTINGS)
	doc.update({"document": document, **how})
	doc.save(ignore_permissions=True)
	_set_count(_counter(document, how, getdate(today()), _year_begins()), count - 1)
	return _shown(document)
