# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""GST for a month, sorted the way a return asks for it.

No tax is worked out here. India Compliance's own reports say which section every invoice
belongs to and what tax is on it; this module picks the month, adds up what they return and
finds the invoice or bill behind each line.

A supplier's bill counts in the month it was entered, whatever date is printed on it,
because that is when its GST reached the books.
"""

import io
import json
from datetime import datetime

import frappe
from frappe.desk.query_report import run
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.profit_first import accounts as pf_accounts

TAXES = ("cgst", "sgst", "igst")

# The return's own headings, under the words the app uses for them. Anything not named
# here is still shown, under "other", so the sections always add up to the total.
SECTIONS = {
	"B2B, SEZ, DE": "registered",
	"B2C (Large)": "unregistered",
	"B2C (Others)": "unregistered",
	"Credit/Debit Notes (Registered)": "credit_notes",
	"Credit/Debit Notes (Unregistered)": "credit_notes",
	"Nil-Rated, Exempted, Non-GST": "no_gst",
}


def _asked(month) -> frappe._dict:
	"""``{start, end, company, gstin}`` for ``month``, written 2027-01; last month if blank."""
	permissions.require_role(*permissions.SEES_BOOKS)
	this_month = get_first_day(today())
	try:
		start = (
			datetime.strptime(month, "%Y-%m").date() if month else get_first_day(add_months(this_month, -1))
		)
	except ValueError:
		start = None
	if not start or start > this_month:
		frappe.throw("Select a month that has started.")
	company = pf_accounts.default_company()
	return frappe._dict(
		start=start,
		end=get_last_day(start),
		company=company,
		gstin=frappe.db.get_value("Company", company, "gstin"),
	)


def _report(name, asked, **filters) -> list[dict]:
	with billing._as_engine():
		found = run(
			name,
			filters={
				"company": asked.company,
				"company_gstin": asked.gstin,
				"from_date": str(asked.start),
				"to_date": str(asked.end),
				"date_range": [str(asked.start), str(asked.end)],
				**filters,
			},
			ignore_prepared_report=True,
		)
	return [row for row in found.get("result") or [] if isinstance(row, dict)]


def _add(into, row, sign=1) -> None:
	into["taxable"] = flt(into.get("taxable", 0.0) + sign * flt(row.get("taxable_value")), 2)
	for tax in TAXES:
		into[tax] = flt(into.get(tax, 0.0) + sign * flt(row.get(f"{tax}_amount")), 2)


def _total(rows) -> dict:
	return {key: flt(sum(row[key] for row in rows), 2) for key in ("taxable", *TAXES)}


def _orders(numbers) -> dict[str, str]:
	"""``{invoice or credit note: the sale it belongs to}``, for opening it in the app."""
	against = {
		si.name: si.return_against or si.name
		for si in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", numbers or [""]]},
			fields=["name", "return_against"],
			limit_page_length=0,
		)
	}
	sales = dict(
		frappe.get_all(
			"Customer Order",
			filters={"sales_invoice": ["in", list(against.values()) or [""]]},
			fields=["sales_invoice", "name"],
			as_list=True,
			limit_page_length=0,
		)
	)
	return {number: sales[invoice] for number, invoice in against.items() if invoice in sales}


def _sales(asked) -> list[dict]:
	"""One row for each invoice and credit note in each section, oldest first."""
	out: dict[tuple, dict] = {}
	for row in _report("GST Sales Register Beta", asked, summary_by="Summary by HSN"):
		section = SECTIONS.get(row.get("invoice_category"), "other")
		doc = out.setdefault(
			(section, row["invoice_no"]),
			{
				"section": section,
				"number": row["invoice_no"],
				"date": str(row["posting_date"]),
				"party": row["customer_name"],
				"credit_note": bool(row.get("is_return")),
			},
		)
		_add(doc, row)
	orders = _orders([number for _section, number in out])
	for doc in out.values():
		doc["order"] = orders.get(doc["number"])
	return sorted(out.values(), key=lambda d: (d["date"], d["number"]))


def _purchases(asked) -> list[dict]:
	"""One row for each supplier bill that carries GST, oldest first."""
	out: dict[str, dict] = {}
	for row in _report(
		"GST Purchase Register Beta",
		asked,
		summary_by="Summary by Invoice",
		sub_section="4",
		filter_by="Posting Date",
	):
		if row.get("invoice_category") not in ("ITC Available", "ITC Reversed"):
			continue
		doc = out.setdefault(row["voucher_no"], {"name": row["voucher_no"]})
		_add(doc, row, -1 if row["invoice_category"] == "ITC Reversed" else 1)
	bills = {
		b.name: b
		for b in frappe.get_all(
			"Purchase Invoice",
			filters={"name": ["in", list(out) or [""]]},
			fields=["name", "supplier_name", "bill_no", "bill_date", "posting_date"],
			limit_page_length=0,
		)
	}
	rows = []
	for name, doc in out.items():
		bill = bills.get(name)
		if not bill or not any(doc[tax] for tax in TAXES):
			continue
		rows.append(
			{
				**doc,
				"number": bill.bill_no or name,
				"party": bill.supplier_name,
				"date": str(bill.bill_date or bill.posting_date),
				"entered": str(bill.posting_date),
			}
		)
	return sorted(rows, key=lambda d: (d["entered"], d["name"]))


def _hsn(asked) -> list[dict]:
	return [
		{
			"hsn": row["hsn_code"],
			"unit": row["uom"],
			"qty": row["quantity"],
			"rate": row["tax_rate"],
			"registered": row["invoice_type"] == "B2B",
			"taxable": row["total_taxable_value"],
			**{tax: row[f"total_{tax}_amount"] for tax in TAXES},
		}
		for row in _report("HSN-wise-summary of outward supplies", asked, bifurcate_hsn=1)
	]


@frappe.whitelist(methods=["GET"])
def month(month=None) -> dict:
	"""GST on the month's sales and purchases, and every invoice and bill behind it."""
	asked = _asked(month)
	out = {"month": str(asked.start)[:7], "registered": bool(asked.gstin)}
	if not asked.gstin:
		return out
	sales, purchases = _sales(asked), _purchases(asked)
	return {
		**out,
		"sales": sales,
		"sales_total": _total(sales),
		"hsn": _hsn(asked),
		"purchases": purchases,
		"purchases_total": _total(purchases),
	}


def _return_filters(month) -> tuple[frappe._dict, str]:
	asked = _asked(month)
	if not asked.gstin:
		frappe.throw("This business has no GST number, so there is no GST return.")
	return asked, json.dumps(
		{
			"company": asked.company,
			"company_gstin": asked.gstin,
			"from_date": str(asked.start),
			"to_date": str(asked.end),
			"bifurcate_hsn": 1,
		}
	)


@frappe.whitelist(methods=["GET"])
def excel(month=None):
	"""The month as an Excel file: a sheet for each GSTR-1 section, then the purchases."""
	from india_compliance.gst_india.report.gstr_1.gstr_1 import get_gstr1_excel
	from openpyxl import load_workbook

	asked, filters = _return_filters(month)
	with billing._as_engine():
		get_gstr1_excel(filters)
	book = load_workbook(io.BytesIO(frappe.response["filecontent"]))
	sheet = book.create_sheet("Purchases")
	sheet.append(
		["Supplier", "Bill Number", "Bill Date", "Entered On", "Taxable Value", "CGST", "SGST", "IGST"]
	)
	for row in _purchases(asked):
		sheet.append(
			[
				row["party"],
				row["number"],
				getdate(row["date"]),
				getdate(row["entered"]),
				row["taxable"],
				*(row[tax] for tax in TAXES),
			]
		)
	for column, width in zip("ABCDEFGH", (32, 18, 12, 12, 14, 12, 12, 12), strict=True):
		sheet.column_dimensions[column].width = width
	out = io.BytesIO()
	book.save(out)
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["filename"] = f"GST-{str(asked.start)[:7]}.xlsx"


@frappe.whitelist(methods=["GET"])
def portal_file(month=None):
	"""The month's GSTR-1 as the file the GST portal takes."""
	from india_compliance.gst_india.report.gstr_1.gstr_1 import get_gstr1_json

	_, filters = _return_filters(month)
	with billing._as_engine():
		made = get_gstr1_json(filters)
	frappe.response["filename"] = made["file_name"]
	frappe.response["filecontent"] = frappe.as_json(made["data"], indent=None).encode()
	frappe.response["type"] = "binary"
