# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The accounts as the owner of a goods business reads them.

ERPNext's own reports give every figure; this module picks the lines worth showing and puts
them in the order a shop thinks in: sales, cost of goods, expenses, what is left. Accounts
keep their names here; ``owner-app/lib/reports.ts`` holds the words shown for them. The Excel
and CSV files stay as ERPNext makes them, in ``financial_reports``, because the accountant
works from those.

Always the whole business: these screens have no branch to pick.
"""

import frappe
from erpnext.accounts.utils import FiscalYearError
from frappe.utils import add_days, add_months, cint, date_diff, flt, get_first_day, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing, gst_report
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting import financial_reports as books

# Account types that are the cost of what was sold, not of running the shop.
COST = ("Cost of Goods Sold", "Stock Adjustment", "Expenses Included In Valuation")
# Days past the due date, up to and including the number; the last group has no end.
AGES = (0, 30, 60, 90, None)


def _reader():
	permissions.require_role(*permissions.SEES_BOOKS)


def _centers():
	return branch_mod.scope_cost_centers(branch_mod.scope(None))


def _run(report, kind, start, end, **more) -> tuple[list, list[str]]:
	"""``(raw rows, the columns that hold figures)`` of one ERPNext report."""
	filters = books._filters(kind, start, end, "Yearly", branch_mod._company(), _centers())
	with billing._as_engine():
		result = books.run(report, filters={**filters, **more}, ignore_prepared_report=True)
	columns = [c["fieldname"] for c in books._columns(result.get("columns"), kind)]
	return [r for r in result.get("result") or [] if isinstance(r, dict) and r], columns


def _accounts(rows) -> dict:
	"""``{account: its record}`` for the rows that are one real account, not a group or a total."""
	names = [r["account"] for r in rows if r.get("is_group") == 0]
	found = frappe.get_all(
		"Account",
		filters={"name": ["in", names or [""]]},
		fields=["name", "account_name", "account_type", "root_type", "lft"],
		limit_page_length=0,
	)
	return {a.name: a for a in found}


# --------------------------------------------------------------------------- #
# Profit & Loss
# --------------------------------------------------------------------------- #
def _indirect_income():
	"""Where income that is not sales sits: interest, a discount from a supplier."""
	return frappe.db.get_value(
		"Account",
		{"company": branch_mod._company(), "account_name": "Indirect Income", "is_group": 1},
		["lft", "rgt"],
	) or (0, 0)


def _earned(start, end) -> dict:
	"""``{account: (its group, its short name, amount)}`` for one period."""
	rows, columns = _run("Profit and Loss Statement", "statement", start, end)
	figures = [c for c in columns if c not in ("account", "total")]
	accounts, (first, last) = _accounts(rows), _indirect_income()
	out = {}
	for r in rows:
		a = accounts.get(r.get("account"))
		if not a:
			continue
		if a.root_type == "Income":
			group = "other_income" if first < a.lft < last else "sales"
		else:
			group = "cost" if a.account_type in COST else "expenses"
		out[a.name] = (group, a.account_name, flt(sum(flt(r.get(f)) for f in figures), 2))
	return out


def _profit(start, end, compare=False) -> dict:
	start, end = getdate(start), getdate(end)
	periods = [(start, end)]
	if compare:
		periods.append((get_first_day(add_months(start, -1)), add_days(get_first_day(start), -1)))
	earned = [_earned(*periods[0])]
	if compare:
		try:
			earned.append(_earned(*periods[1]))
		except FiscalYearError:
			# The month before is older than the accounts: there is nothing to set beside this one.
			periods.pop()

	accounts = {}
	for n, period in enumerate(earned):
		for name, (group, short, amount) in period.items():
			line = accounts.setdefault(
				name, {"id": name, "account": short, "group": group, "amounts": [0.0] * len(periods)}
			)
			line["amounts"][n] = amount
	lines = [a for a in accounts.values() if any(a["amounts"])]

	def total(group):
		of = [a["amounts"] for a in lines if a["group"] == group]
		return [flt(sum(amounts[n] for amounts in of), 2) for n in range(len(periods))]

	totals = {group: total(group) for group in ("sales", "cost", "other_income", "expenses")}
	totals["gross"] = [flt(s - c, 2) for s, c in zip(totals["sales"], totals["cost"], strict=True)]
	totals["net"] = [
		flt(g + o - e, 2)
		for g, o, e in zip(totals["gross"], totals["other_income"], totals["expenses"], strict=True)
	]
	return {
		"periods": [{"start": str(s), "end": str(e)} for s, e in periods],
		"accounts": lines,
		"totals": totals,
		"has_unstocked": _bought_outside_stock(
			[a["id"] for a in lines if a["group"] == "cost"], periods[-1][0], end
		),
	}


def _bought_outside_stock(accounts, start, end) -> bool:
	"""Whether the cost of goods holds things bought but not kept in stock, such as packing:
	they are a cost the day they are bought, even in a month with no sales."""
	return bool(
		accounts
		and frappe.db.exists(
			"GL Entry",
			{
				"account": ["in", accounts],
				"voucher_type": "Purchase Invoice",
				"is_cancelled": 0,
				"posting_date": ["between", [start, end]],
			},
		)
	)


@frappe.whitelist(methods=["GET"])
def profit_and_loss(start, end, compare=0) -> dict:
	"""Sales down to net profit; ``compare`` sets the whole month before beside it."""
	_reader()
	return _profit(start, end, cint(compare))


# --------------------------------------------------------------------------- #
# the entries behind an amount in it
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["GET"])
def entries(account, start, end) -> dict:
	"""What one line of the Profit & Loss is made of, month by month, newest first."""
	_reader()
	a = frappe.db.get_value(
		"Account",
		{"name": str(account or ""), "company": branch_mod._company(), "is_group": 0},
		["name", "account_name", "account_type", "root_type"],
		as_dict=True,
	)
	# ERPNext reads a missing account as "every account", so never let one through.
	if not a or a.root_type not in ("Income", "Expense"):
		frappe.throw(frappe._("Select an amount in Profit & Loss."))
	rows, _columns = _run("General Ledger", "ledger", start, end, account=[a.name])
	# Closing a year empties these accounts into capital. That is not income or an expense.
	rows = [r for r in rows if r.get("voucher_no") and r.get("voucher_type") != "Period Closing Voucher"]
	sign = -1 if a.root_type == "Income" else 1
	about = _about(rows)
	months: dict[str, dict] = {}
	for r in sorted(rows, key=lambda r: (str(r["posting_date"]), r["voucher_no"]), reverse=True):
		amount = flt(sign * (flt(r.get("debit")) - flt(r.get("credit"))), 2)
		month = months.setdefault(str(r["posting_date"])[:7], {"total": 0.0, "rows": []})
		month["total"] = flt(month["total"] + amount, 2)
		month["rows"].append(
			{
				"date": str(r["posting_date"]),
				"type": r["voucher_type"],
				"number": r["voucher_no"],
				"who": None,
				"href": None,
				**about.get(r["voucher_no"], {}),
				"amount": amount,
			}
		)
	return {
		"account": a.account_name,
		"without_gst": a.root_type == "Income" or a.account_type in COST,
		"months": [{"month": key, **month} for key, month in months.items()],
	}


def _about(rows) -> dict[str, dict]:
	"""Who each entry was with and the screen that opens it: the ledger itself often names
	only the other account."""
	numbers: dict[str, list] = {}
	for r in rows:
		numbers.setdefault(r["voucher_type"], []).append(r["voucher_no"])

	def read(doctype, by, *fields, of=None):
		names = numbers.get(of or doctype)
		if not names:
			return []
		return frappe.get_all(doctype, filters={by: ["in", names]}, fields=list(fields), limit_page_length=0)

	out = {}
	orders = gst_report._orders(numbers.get("Sales Invoice"))
	for si in read("Sales Invoice", "name", "name", "customer_name", "is_return"):
		order = orders.get(si.name)
		out[si.name] = {"who": si.customer_name, "href": order and f"/bills/{order}"}
		if si.is_return:
			out[si.name]["type"] = "Credit note"
	for pi in read("Purchase Invoice", "name", "name", "supplier_name", "bill_no"):
		out[pi.name] = {
			"who": pi.supplier_name,
			"number": pi.bill_no or pi.name,
			"href": f"/purchases/{pi.name}",
		}
	for pe in read("Payment Entry", "name", "name", "party_name"):
		out[pe.name] = {"who": pe.party_name}
	for e in read("Expense", "journal_entry", "name", "journal_entry", "vendor", "notes", of="Journal Entry"):
		out[e.journal_entry] = {
			"type": "Expense",
			"number": None,
			"who": e.vendor or e.notes,
			"href": f"/expenses/{e.name}",
		}
	return out


# --------------------------------------------------------------------------- #
# Balance Sheet
# --------------------------------------------------------------------------- #
_OPENS = {"Cash": "cash_book", "Bank": "bank_book", "Receivable": "receivables"}


@frappe.whitelist(methods=["GET"])
def balance_sheet(on=None) -> dict:
	"""What the business owns, what it owes and what is the owner's, on one day."""
	_reader()
	on = getdate(on or today())
	start = books._fy(on, branch_mod._company())[1]
	rows, columns = _run("Balance Sheet", "statement", start, on, accumulated_values=1)
	figure, accounts = columns[-1], _accounts(rows)
	sides = {"Asset": [], "Liability": [], "Equity": []}
	moved = False
	for r in rows:
		a, amount = accounts.get(r.get("account")), flt(r.get(figure), 2)
		if not a or not amount:
			continue
		side = a.root_type
		if a.account_type == "Temporary" and side == "Asset":
			# The other half of what was counted in on the first day. ERPNext lists it as a
			# negative asset; it is what the owner had put in before the app.
			side, amount, moved = "Equity", -amount, True
		sides[side].append({"account": a.account_name, "amount": amount, "opens": _OPENS.get(a.account_type)})
	# Two lines when the year before was never closed: what it left, and what this one added.
	profit = flt(sum(flt(r.get(figure)) for r in rows if "Profit / Loss" in str(r.get("account"))), 2)
	total = {side: flt(sum(line["amount"] for line in lines), 2) for side, lines in sides.items()}
	return {
		"assets": sides["Asset"],
		"liabilities": sides["Liability"],
		"capital": sides["Equity"],
		"profit": profit,
		"total_assets": total["Asset"],
		"total_liabilities": total["Liability"],
		"total_capital": flt(total["Equity"] + profit, 2),
		"total_both": flt(total["Liability"] + total["Equity"] + profit, 2),
		"has_opening": moved,
	}


# --------------------------------------------------------------------------- #
# Cash Flow
# --------------------------------------------------------------------------- #
def _moved(account_types, *dates) -> float:
	"""Debit less credit on these kinds of account over ``dates``, a filter on the posting date."""
	accounts = frappe.get_all(
		"Account",
		filters={"company": branch_mod._company(), "account_type": ["in", account_types]},
		pluck="name",
	)
	filters = {
		"company": branch_mod._company(),
		"account": ["in", accounts or [""]],
		"posting_date": dates,
		"is_cancelled": 0,
	}
	if (centers := _centers()) is not None:
		filters["cost_center"] = ["in", centers or [""]]
	moved = frappe.get_all("GL Entry", filters=filters, fields=["sum(debit) as d", "sum(credit) as c"])[0]
	return flt(flt(moved.d) - flt(moved.c), 2)


@frappe.whitelist(methods=["GET"])
def cash_flow(start, end) -> dict:
	"""Why cash and bank together went up or down: net profit, then each kind of balance."""
	_reader()
	# By month, because ERPNext gives a period only the profit of the financial year it ends in.
	data = books.build("cash_flow", start, end, "Monthly")
	figures = [c["fieldname"] for c in data["columns"] if c["fieldname"] not in ("section", "total")]
	amount = lambda row: flt(sum(flt(row[f]) for f in figures), 2)  # noqa: E731
	lines = [{"line": row["section"], "amount": amount(row)} for row in data["rows"] if row["_indent"]]
	# What was counted in when the business began here is inside the line for everything else.
	brought = -_moved(["Temporary"], "between", [getdate(start), getdate(end)])
	for line in lines:
		if line["line"] == books.OTHER_BALANCES:
			line["amount"] = flt(line["amount"] - brought, 2)
	lines.append({"line": "Temporary Opening", "amount": brought})
	net = amount(data["rows"][-1]) if data["rows"] else 0.0
	before = _moved(["Cash", "Bank"], "<", getdate(start))
	return {
		"lines": [line for line in lines if line["amount"]],
		"net": net,
		"opening": before,
		"closing": flt(before + net, 2),
	}


# --------------------------------------------------------------------------- #
# Receivables by age
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["GET"])
def receivables(on=None) -> dict:
	"""Every unpaid invoice by how late it is on that day, and the advances held, apart."""
	from netgainz.net_gainz.operations import opening

	_reader()
	on = getdate(on or today())
	rows, _columns = _run("Accounts Receivable", "ageing", on, on)
	# A balance from before the app goes by the number and the date on the owner's own invoice:
	# in the accounts it can be no older than their first day.
	before = {
		si.name: si
		for si in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", [r.get("voucher_no") for r in rows] or [""]], "is_opening": "Yes"},
			fields=["name", "po_no", "po_date"],
			limit_page_length=0,
		)
	}
	unpaid, credits = [], []
	for r in rows:
		amount = flt(r.get("outstanding"), 2)
		if not r.get("party") or not amount:
			continue
		number = r.get("voucher_no")
		old = before.get(number)
		line = {
			"customer": r["party"],
			"customer_name": r.get("customer_name") or r["party"],
			"number": (old.po_no or opening.LABEL) if old else number,
			"date": str(r.get("posting_date")),
			"amount": abs(amount),
		}
		if amount < 0:
			credits.append({**line, "advance": r.get("voucher_type") != "Sales Invoice"})
			continue
		due = getdate((old and old.po_date) or r.get("due_date") or r.get("posting_date"))
		unpaid.append({**line, "due": str(due), "overdue": max(0, date_diff(on, due))})
	unpaid.sort(key=lambda line: (line["due"], line["number"] or ""))
	ages = [{"up_to": days, "amount": 0.0} for days in AGES]
	for line in unpaid:
		age = next(a for a in ages if a["up_to"] is None or line["overdue"] <= a["up_to"])
		age["amount"] = flt(age["amount"] + line["amount"], 2)
	total, held = (flt(sum(line["amount"] for line in lines), 2) for lines in (unpaid, credits))
	return {
		"ages": ages,
		"total": total,
		"held": held,
		"net": flt(total - held, 2),
		"unpaid": unpaid,
		"credits": credits,
	}


# --------------------------------------------------------------------------- #
# the Reports page
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	"""This month's profit beside last month's, and what is owed, owing and held today."""
	from netgainz.net_gainz.operations import goods, parties

	_reader()
	owing, due = parties.owing(), parties.payable()
	return {
		"profit": _profit(get_first_day(today()), today(), compare=True),
		"receivables": {"amount": flt(sum(c["owed"] for c in owing), 2), "customers": len(owing)},
		"payables": {"amount": flt(sum(b["balance"] for b in due), 2), "bills": len(due)},
		"cash": _moved(["Cash"], "<=", getdate(today())),
		"bank": _moved(["Bank"], "<=", getdate(today())),
		"stock": goods.list_goods()["stock_value"],
	}
