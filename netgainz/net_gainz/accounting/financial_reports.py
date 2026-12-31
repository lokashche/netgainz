# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Stage 11.5 — financial reports for the owner-app, from ERPNext's own reports.

No accounting maths here: each report is ERPNext's (Profit and Loss Statement,
Balance Sheet, Cash Flow, Trial Balance, General Ledger, Accounts Receivable) run
with the gym's company, the period asked for and — when the branch switcher is on
one branch — that branch's cost center. This module only picks the filters and
flattens the result to plain columns + rows the owner-app can draw and download. The one
exception is ERPNext's cash flow, which leaves out a line and part of a profit: see
``_count_every_balance`` and ``_count_every_year``.

For the owner and their accountant: these are the whole books. ERPNext opens its reports
only to roles of its own, which no login of ours holds, so each one is run as the engine
once the person asking has been checked.
"""

import io

import frappe
from erpnext.accounts.report.cash_flow.cash_flow import get_account_type_based_data
from erpnext.accounts.report.financial_statements import get_period_list
from erpnext.accounts.utils import get_fiscal_year
from frappe import _
from frappe.desk.query_report import run
from frappe.utils import flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.accounting import branch as branch_mod

# key -> (ERPNext report, kind, gym-language title)
REPORTS = {
	"profit_and_loss": ("Profit and Loss Statement", "statement", "Profit & Loss"),
	"balance_sheet": ("Balance Sheet", "statement", "Balance Sheet — what the gym owns and owes"),
	"cash_flow": ("Cash Flow", "statement", "Cash Flow — money in and out"),
	"trial_balance": ("Trial Balance", "trial", "Trial Balance"),
	"general_ledger": ("General Ledger", "ledger", "Day Book — every entry, by date"),
	"cash_book": ("General Ledger", "cash", "Cash Book"),
	"bank_book": ("General Ledger", "bank", "Bank Book (UPI, card, bank transfer)"),
	"receivables": ("Accounts Receivable", "ageing", "Who owes the gym, and for how long"),
}

# The ledger reports carry ~20 columns; these are the ones a person reads.
_KEEP = {
	"ledger": [
		"posting_date",
		"account",
		"party",
		"voucher_type",
		"voucher_no",
		"debit",
		"credit",
		"balance",
		"remarks",
	],
	"ageing": [
		"party",
		"voucher_no",
		"posting_date",
		"due_date",
		"invoiced",
		"paid",
		"outstanding",
		"range1",
		"range2",
		"range3",
		"range4",
		"range5",
	],
}


OTHER_BALANCES = "Net Change in GST and other balances"


def _fy(date, company):
	return get_fiscal_year(date, company=company)  # (name, start, end); throws if none


def _filters(kind, start, end, periodicity, company, ccs):
	start, end = getdate(start), getdate(end)
	if kind == "statement":
		f = {
			"company": company,
			"filter_based_on": "Date Range",
			"period_start_date": start,
			"period_end_date": end,
			"from_fiscal_year": _fy(start, company)[0],
			"to_fiscal_year": _fy(end, company)[0],
			"periodicity": periodicity or "Monthly",
			"presentation_currency": frappe.get_cached_value("Company", company, "default_currency"),
		}
		if ccs:
			f["cost_center"] = ccs
		return f
	if kind == "trial":
		fy, _, fy_end = _fy(start, company)
		# ponytail: one financial year per run (ERPNext's rule); a range crossing
		# 31 March is cut at the year end.
		f = {"company": company, "fiscal_year": fy, "from_date": start, "to_date": min(end, getdate(fy_end))}
		if ccs:
			f["cost_center"] = ccs[0]
		return f
	if kind == "ageing":
		f = {
			"company": company,
			"report_date": end,
			"ageing_based_on": "Due Date",
			"range": "30, 60, 90, 120",
			"party_type": "Customer",
		}
		if ccs:
			f["cost_center"] = ccs[0]
		return f
	f = {
		"company": company,
		"from_date": start,
		"to_date": end,
		"group_by": "Group by Voucher (Consolidated)",
	}
	if kind in ("cash", "bank"):
		f["account"] = frappe.get_all(
			"Account",
			filters={"company": company, "account_type": kind.title(), "is_group": 0},
			pluck="name",
		)
	if ccs:
		f["cost_center"] = ccs
	return f


def _columns(raw, kind):
	cols = []
	for c in raw or []:
		if isinstance(c, str):  # "Label:Fieldtype/Options:width"
			label, _, rest = c.partition(":")
			c = {
				"label": label,
				"fieldname": frappe.scrub(label),
				"fieldtype": rest.split(":")[0].split("/")[0],
			}
		if c.get("hidden") or not c.get("fieldname"):
			continue
		cols.append(
			{
				"fieldname": c["fieldname"],
				"label": c.get("label") or c["fieldname"],
				"fieldtype": c.get("fieldtype") or "Data",
			}
		)
	keep = _KEEP.get(kind if kind not in ("cash", "bank") else "ledger")
	if keep:
		by = {c["fieldname"]: c for c in cols}
		cols = [by[f] for f in keep if f in by]
	return [c for c in cols if c["fieldname"] != "currency"]


def _rows(raw, columns):
	names = [c["fieldname"] for c in columns]
	out = []
	for r in raw or []:
		if isinstance(r, list | tuple) or not r:
			continue
		label = r.get("account_name") or r.get("section_name") or r.get("section")
		row = {n: r.get(n) for n in names}
		# Statements put the readable name in account_name / section; ERPNext quotes
		# its computed lines ("'Profit for the year'").
		for key in ("account", "section"):
			if key in row and (label or row[key]):
				row[key] = str(label or row[key]).strip("'")
		row["_indent"] = int(r.get("indent") or 0)
		# Who or what a ledger line was with. Not a column: the tables are wide enough.
		row["_against"] = r.get("against")
		out.append(row)
	return out


def _count_every_year(rows, columns, earned):
	"""Give each column of the cash flow the profit of all its dates, as the Profit & Loss has it.

	ERPNext's cash flow counts only the financial year a column ends in, so one that runs past a
	year end is short by what was earned before it. ``earned`` is the Profit & Loss, whose columns
	are the same.
	"""
	label = _("Profit for the year")
	profit = next((row for row in earned if row["account"] == label), {})
	line = next((row for row in rows if row["section"] == label), None)
	if not (profit or line):
		return
	if not line:
		# Nothing was earned in the later year, and ERPNext leaves out a line of zeros.
		line = {"section": label, "_indent": 1, "_against": None}
		rows.insert(1, line)
	operations = next(row for i, row in enumerate(rows) if i and not row["_indent"])
	for key in (c["fieldname"] for c in columns if c["fieldname"] != "section"):
		missing = flt(flt(profit.get(key)) - flt(line.get(key)), 2)
		line[key] = flt(line.get(key)) + missing
		for total in (operations, rows[-1]):
			total[key] = flt(total[key]) + missing


def _changes(filters, *account_types) -> list[dict]:
	"""Credit less debit on each kind of account, by period, as ERPNext's cash flow counts it: a newer
	version leaves out opening entries."""
	f = frappe._dict(filters)
	periods = get_period_list(
		f.from_fiscal_year,
		f.to_fiscal_year,
		f.period_start_date,
		f.period_end_date,
		f.filter_based_on,
		f.periodicity,
		company=f.company,
	)
	return [get_account_type_based_data(f.company, kind, periods, None, f) for kind in account_types]


def opening_capital(start, end) -> float:
	"""What was counted in when the business began here, as far as the cash flow of these dates has it."""
	company = branch_mod._company()
	ccs = branch_mod.scope_cost_centers(branch_mod.scope(None))
	return flt(
		_changes(_filters("statement", start, end, "Monthly", company, ccs), "Temporary")[0]["total"], 2
	)


def _count_every_balance(rows, columns, filters):
	"""Make the cash flow end on what cash and bank moved by.

	ERPNext's report has a line for customers, suppliers, stock, fixed assets and capital. Older
	versions have none for GST held or paid, so their "Net Change in Cash" is out by that much.
	What is left out goes on a line of its own, and into the two totals below it. Newer versions
	have that line, in the same place: it keeps its figures and takes our name.
	"""
	# Money that came in is negative here.
	moved = _changes(filters, "Cash", "Bank")
	# The first total is that of operations; the last is the net change.
	at = next(i for i, row in enumerate(rows) if i and not row["_indent"])
	theirs = _("Net Change in Other Balance Sheet Accounts")
	line = next((row for row in rows if row["section"] == theirs), None)
	totals = (rows[at], rows[-1])
	if not line:
		line = {"_indent": 1, "_against": None}
		rows.insert(at, line)
	line["section"] = OTHER_BALANCES
	for key in (c["fieldname"] for c in columns if c["fieldname"] != "section"):
		missing = flt(-sum(flt(m.get(key)) for m in moved) - flt(totals[1][key]), 2)
		line[key] = flt(flt(line.get(key)) + missing, 2)
		for total in totals:
			total[key] = flt(flt(total[key]) + missing, 2)


def build(report, start, end, periodicity=None, branch=None) -> dict:
	if report not in REPORTS:
		frappe.throw(f"Unknown report {report}.")
	erp_report, kind, title = REPORTS[report]
	company = branch_mod._company()
	ccs = branch_mod.scope_cost_centers(branch_mod.scope(branch))
	filters = _filters(kind, start, end, periodicity, company, ccs)
	if report == "balance_sheet":
		# A balance is all that came before the day, not what these dates added to it.
		filters["accumulated_values"] = 1
	if kind == "ageing" and (
		getdate(end) < getdate(today())
		or frappe.db.get_single_value("Business Settings", "vertical") == "Event Props"
	):
		# Days overdue on the day asked for: left to itself ERPNext counts up to today. A day still to
		# come counts up to today all the same, because this screen opens on the end of the month.
		# Event Props has a screen of its own, which counts to the day asked for whichever it is.
		# ERPNext renamed this filter, and a version ignores the name it does not know.
		filters["age_as_on"] = filters["calculate_ageing_with"] = "Report Date"
	with billing._as_engine():
		result = run(erp_report, filters=filters, ignore_prepared_report=True)
	columns = _columns(result.get("columns"), kind)
	# ERPNext reads an EMPTY account list as "every account": a gym with no bank
	# account would get the whole ledger as its Bank Book.
	no_accounts = kind in ("cash", "bank") and not filters["account"]
	rows = [] if no_accounts else _rows(result.get("result"), columns)
	if report == "cash_flow" and rows:
		_count_every_year(rows, columns, build("profit_and_loss", start, end, periodicity, branch)["rows"])
		_count_every_balance(rows, columns, filters)
	return {"report": report, "title": title, "columns": columns, "rows": rows}


@frappe.whitelist()
def get_financial_report(report, start, end, periodicity=None, branch=None) -> dict:
	"""One financial report as plain columns + rows."""
	permissions.require_role(*permissions.SEES_BOOKS)
	return build(report, start, end, periodicity, branch)


@frappe.whitelist()
def accountant_pack(start, end, branch=None):
	"""One Excel file for the accountant — P&L, Balance Sheet, Cash Flow,
	Trial Balance and the Day Book for the period, one sheet each."""
	from openpyxl import Workbook

	permissions.require_role(*permissions.SEES_BOOKS)
	wb = Workbook()
	wb.remove(wb.active)
	for key in ("profit_and_loss", "balance_sheet", "cash_flow", "trial_balance", "general_ledger"):
		data = build(key, start, end, "Monthly", branch)
		ws = wb.create_sheet(REPORTS[key][0][:31])
		ws.append([c["label"] for c in data["columns"]])
		for r in data["rows"]:
			ws.append(
				[
					("  " * r["_indent"] + str(r[c["fieldname"]] or "")) if i == 0 else r[c["fieldname"]]
					for i, c in enumerate(data["columns"])
				]
			)
	buf = io.BytesIO()
	wb.save(buf)
	frappe.response["filename"] = f"accounts-{start}-to-{end}.xlsx"
	frappe.response["filecontent"] = buf.getvalue()
	frappe.response["type"] = "binary"
