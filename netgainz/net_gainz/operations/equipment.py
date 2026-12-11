# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The equipment register — what the business owns, what it costs to keep, and when
it will need replacing.

A gym's treadmills and a turf's floodlights are the largest cheques the owner ever
writes, and the easiest to lose sight of: bought once, then forgotten until one
breaks. This is a register for the owner, not an asset-accounting module:

* **Nothing is depreciated in the books.** The method and the rates are the
  accountant's call, and a number the software invented would end up in a tax
  return. What is shown is INDICATIVE: a straight-line value from the purchase date
  over the expected life, and the monthly amount that would have to be set aside to
  replace the item when that life is up. Neither is ever posted.
* **The money that IS real goes through the existing rails.** Recording a purchase
  files one Expense. Profit First is cash-based, so the spend counts in Operating
  Expenses the month the cash left — but the Expense's ledger is a fixed-asset
  account, so the P&L is not charged with a five-year machine in one month and the
  balance sheet carries it at cost. A repair or a paid service is an ordinary
  operating expense. A sale is a Journal Entry bringing the cash in against the
  asset ledger: it is not income, and it never reaches the collected-cash read.
* **Something already owned posts nothing.** An opening balance for equipment bought
  before the books began is the accountant's entry to make, not a guess from here.
* **Small gear is counted, not capitalised.** Balls, bibs and bands (``is_asset``
  off) are kept for their number and their reminders; buying them is a plain expense.

Gain or loss when an item is sold is likewise left to the accountant: only they know
what it has been written down to.
"""

from __future__ import annotations

import frappe
from frappe.utils import add_days, cint, flt, getdate, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import branch, currency, payment_modes, period_lock

# The same module, for functions whose ``branch`` argument shadows the name above.
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.accounting.provisioning import _company
from netgainz.net_gainz.doctype.equipment.equipment import IN_USE, RETIRED, SOLD, STATUSES, UNDER_REPAIR
from netgainz.net_gainz.doctype.equipment_service.equipment_service import KINDS
from netgainz.net_gainz.doctype.expense.expense import _provision_category_account

PURCHASE_CATEGORY = "Equipment purchase"
REPAIRS_CATEGORY = "Repairs and maintenance"
GEAR_CATEGORY = "Sports gear and supplies"
CATEGORY_NOTES = {
	PURCHASE_CATEGORY: "Machines and fittings bought to keep. Carried in the books at cost, not charged to one month.",
	REPAIRS_CATEGORY: "Servicing and repairing equipment.",
	GEAR_CATEGORY: "Small gear that wears out and is replaced: balls, bibs, bands, cones.",
}

# How far ahead a service or the end of a warranty is worth a word.
ATTENTION_DAYS = 14
HELD = (IN_USE, UNDER_REPAIR)

FIELDS = [
	"name",
	"equipment_name",
	"category",
	"branch",
	"facility",
	"quantity",
	"is_asset",
	"purchase_date",
	"purchase_cost",
	"vendor",
	"serial_no",
	"warranty_until",
	"service_every_days",
	"last_service_on",
	"next_service_on",
	"useful_life_years",
	"status",
	"retired_on",
	"sale_amount",
	"purchase_expense",
	"status_notes",
	"notes",
]


# --------------------------------------------------------------------------- #
# the indicative figures (pure — no database, so the maths can be tested alone)
# --------------------------------------------------------------------------- #
def age_in_months(purchase_date, on=None) -> int | None:
	"""Whole months since ``purchase_date``; ``None`` when it is not known."""
	if not purchase_date:
		return None
	bought, on = getdate(purchase_date), getdate(on or today())
	months = (on.year - bought.year) * 12 + (on.month - bought.month) - (1 if on.day < bought.day else 0)
	return max(0, months)


def monthly_reserve(cost, life_years) -> float:
	"""What would have to be put aside each month to replace it at the end of its life."""
	months = flt(life_years) * 12
	return flt(flt(cost) / months, 2) if months > 0 and flt(cost) > 0 else 0.0


def indicative_value(cost, life_years, age_months) -> float:
	"""Straight-line: the cost, less one month's share for every whole month owned.
	Never below zero. With no purchase date or no expected life there is nothing to
	write it down by, so it stays at cost."""
	cost, months = flt(cost), flt(life_years) * 12
	if cost <= 0:
		return 0.0
	if age_months is None or months <= 0:
		return flt(cost, 2)
	return flt(max(0.0, cost * (1 - age_months / months)), 2)


def _days_phrase(days: int) -> str:
	return "1 day" if abs(days) == 1 else f"{abs(days)} days"


def attention_for(item, on=None) -> list[str]:
	"""Plain phrases for whatever about this item is worth a word today."""
	if item.get("status") not in HELD:
		return []
	on = getdate(on or today())
	phrases = []
	if item.get("status") == UNDER_REPAIR:
		phrases.append("Under repair")
	if item.get("next_service_on"):
		days = (getdate(item.get("next_service_on")) - on).days
		if days < 0:
			phrases.append(f"Service due {_days_phrase(days)} ago")
		elif days == 0:
			phrases.append("Service due today")
		elif days <= ATTENTION_DAYS:
			phrases.append(f"Service due in {_days_phrase(days)}")
	if item.get("warranty_until"):
		days = (getdate(item.get("warranty_until")) - on).days
		if days == 0:
			phrases.append("Warranty ends today")
		elif 0 < days <= ATTENTION_DAYS:
			phrases.append(f"Warranty ends in {_days_phrase(days)}")
	age = age_in_months(item.get("purchase_date"), on)
	life = flt(item.get("useful_life_years")) * 12
	if cint(item.get("is_asset")) and age is not None and life > 0 and age >= life:
		phrases.append("Past its expected life")
	return phrases


# --------------------------------------------------------------------------- #
# small readers
# --------------------------------------------------------------------------- #
def _company_or_throw() -> str:
	company = _company()
	if not company:
		frappe.throw("No default Company is set. Create or set a Company in ERPNext first.")
	return company


def _date(value):
	return getdate(value) if value not in (None, "") else None


def _branch_for(branch_name, company) -> str | None:
	"""The branch an item belongs to: the one named, else the default — or, for a
	login limited to its own branch, that branch."""
	if branch_name:
		if not frappe.db.exists("Business Branch", branch_name):
			frappe.throw(f"There is no branch called {branch_name}.")
		branch_mod.scope(branch_name)
		return branch_name
	default = branch.ensure_default_branch(company)
	allowed = branch_mod.allowed_branches()
	if allowed and default not in allowed:
		return allowed[0]
	return default


def _payment_mode(payment_mode) -> str:
	mode = (payment_mode or "Cash").strip()
	if mode not in payment_modes.PAYMENT_MODES:
		frappe.throw(f"{mode} is not a way this business pays. Use Cash, UPI, Card or Bank Transfer.")
	return mode


def ensure_category(category, company) -> str:
	"""One of the three categories equipment money is filed under, with its ledger.
	Idempotent. (Which ledger a category gets is decided in ``expense`` — the
	purchase category's is a fixed-asset one, and cannot be re-pointed from here.)"""
	if not frappe.db.exists("Expense Category", category):
		frappe.get_doc(
			{
				"doctype": "Expense Category",
				"category_name": category,
				"pf_bucket": "Operating Expenses",
				"description": CATEGORY_NOTES.get(category),
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_value("Expense Category", category, "expense_account"):
		_provision_category_account(category, company)
	return category


def asset_ledger(company) -> str:
	"""The fixed-asset ledger equipment is carried in."""
	ensure_category(PURCHASE_CATEGORY, company)
	account = frappe.db.get_value("Expense Category", PURCHASE_CATEGORY, "expense_account")
	if not account:
		frappe.throw("The books have no place for fixed assets yet. Finish setting up the business first.")
	return account


def _post_expense(category, amount, day, payment_mode, vendor, item, notes, company) -> str:
	"""File money spent on an item: ONE submitted Expense, tied to it."""
	period_lock.assert_postable(day, company)
	expense = frappe.get_doc(
		{
			"doctype": "Expense",
			"date": day,
			"category": ensure_category(category, company),
			"amount": amount,
			"payment_mode": payment_mode,
			"vendor": vendor,
			"branch": item.branch,
			"equipment": item.name,
			"company": company,
			"notes": notes,
		}
	)
	expense.flags.ignore_permissions = True
	expense.insert()
	expense.submit()
	return expense.name


def _item(name):
	if not name or not frappe.db.exists("Equipment", name):
		frappe.throw("That piece of equipment does not exist.")
	branch_mod.assert_can_see("Equipment", name)
	return frappe.get_doc("Equipment", name)


def _spent_on(items) -> dict[str, float]:
	"""``{equipment: money spent keeping it running}`` — every live Expense tied to the
	item except the one that bought it. Read from the expenses, so a repair typed
	straight into the expense form counts exactly like one logged from here."""
	names = [i.name for i in items]
	if not names:
		return {}
	bought_with = {i.get("purchase_expense") for i in items if i.get("purchase_expense")}
	totals: dict[str, float] = {}
	for row in frappe.get_all(
		"Expense",
		filters={"equipment": ["in", names], "docstatus": ["<", 2]},
		fields=["name", "equipment", "amount"],
		limit_page_length=0,
	):
		if row.name not in bought_with:
			totals[row.equipment] = totals.get(row.equipment, 0.0) + flt(row.amount)
	return totals


def _row(item, spent) -> dict:
	"""One item as the owner app reads it."""
	held = item.get("status") in HELD
	is_asset = cint(item.get("is_asset"))
	age = age_in_months(item.get("purchase_date"))
	cost, life = flt(item.get("purchase_cost")), flt(item.get("useful_life_years"))
	return {
		"name": item.name,
		"equipment_name": item.equipment_name,
		"category": item.get("category"),
		"branch": item.get("branch"),
		"facility": item.get("facility"),
		"quantity": cint(item.get("quantity")) or 1,
		"is_asset": is_asset,
		"purchase_date": str(item.purchase_date) if item.get("purchase_date") else None,
		"purchase_cost": cost,
		"vendor": item.get("vendor"),
		"serial_no": item.get("serial_no"),
		"warranty_until": str(item.warranty_until) if item.get("warranty_until") else None,
		"service_every_days": cint(item.get("service_every_days")),
		"last_service_on": str(item.last_service_on) if item.get("last_service_on") else None,
		"next_service_on": str(item.next_service_on) if item.get("next_service_on") else None,
		"useful_life_years": life,
		"status": item.get("status") or IN_USE,
		"age_months": age,
		# Only what is still held, and carried in the books, has a value to show.
		"book_value": indicative_value(cost, life, age) if held and is_asset else 0.0,
		"repairs_total": flt(spent.get(item.name, 0.0), 2),
		"monthly_reserve": monthly_reserve(cost, life) if held and is_asset else 0.0,
		"attention": attention_for(item),
		"retired_on": str(item.retired_on) if item.get("retired_on") else None,
		"sale_amount": flt(item.get("sale_amount")),
		"purchase_expense": item.get("purchase_expense"),
		"notes": item.get("notes"),
	}


def _one(name) -> dict:
	item = frappe.db.get_value("Equipment", name, FIELDS, as_dict=True)
	return _row(item, _spent_on([item]))


# --------------------------------------------------------------------------- #
# the register
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def list_equipment(branch=None, include_retired=0) -> dict:
	"""Everything the business owns (in the branch scope), with what each has cost to
	keep and an indicative value. Retired and sold items are left out unless asked for."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)

	filters = {} if cint(include_retired) else {"status": ["in", list(HELD)]}
	items = frappe.get_all(
		"Equipment",
		filters=branch_mod.filter_by_branch(filters, branch_mod.scope(branch)),
		fields=FIELDS,
		order_by="equipment_name asc, name asc",
		limit_page_length=0,
	)
	spent = _spent_on(items)
	rows = [_row(item, spent) for item in items]
	return {
		"items": rows,
		"totals": {
			"count": len(rows),
			"cost": flt(sum(r["purchase_cost"] for r in rows), 2),
			"book_value": flt(sum(r["book_value"] for r in rows), 2),
			"repairs_total": flt(sum(r["repairs_total"] for r in rows), 2),
			"monthly_reserve": flt(sum(r["monthly_reserve"] for r in rows), 2),
			"attention": sum(1 for r in rows if r["attention"]),
		},
		"categories": sorted(
			{
				c
				for c in frappe.get_all("Equipment", pluck="category", distinct=True, limit_page_length=0)
				if c
			}
		),
	}


@frappe.whitelist(methods=["POST"])
def save_equipment(
	equipment_name=None,
	category=None,
	branch_name=None,
	facility=None,
	quantity=1,
	is_asset=1,
	purchase_date=None,
	purchase_cost=0,
	vendor=None,
	serial_no=None,
	warranty_until=None,
	service_every_days=0,
	next_service_on=None,
	useful_life_years=5,
	notes=None,
	record_purchase=0,
	payment_mode="Cash",
	name=None,
) -> dict:
	"""Owner: add an item, or (``name`` given) change it.

	``record_purchase`` applies only when the item is being ADDED and has a cost: the
	purchase is then filed as one Expense — on the fixed-asset ledger for something
	carried in the books, a plain expense for small gear. Left off, nothing is posted:
	the item was already owned, and its opening balance is the accountant's to enter.
	"""
	permissions.require_role(permissions.GYM_OWNER)

	company = _company_or_throw()
	if name:
		item = _item(name)
	else:
		item = frappe.new_doc("Equipment")
		item.status = IN_USE
	if facility:
		if not frappe.db.exists("Facility", facility):
			frappe.throw("That facility does not exist.")
		branch_name = branch_name or frappe.db.get_value("Facility", facility, "branch")
	if branch_name or item.is_new():
		item.branch = _branch_for(branch_name, company)

	item.equipment_name = equipment_name if equipment_name not in (None, "") else item.get("equipment_name")
	item.category = category
	item.facility = facility or None
	item.quantity = cint(quantity) or 1
	item.is_asset = cint(is_asset)
	item.purchase_date = _date(purchase_date)
	item.purchase_cost = flt(purchase_cost)
	item.vendor = vendor
	item.serial_no = serial_no
	item.warranty_until = _date(warranty_until)
	item.service_every_days = cint(service_every_days)
	item.useful_life_years = flt(useful_life_years)
	item.notes = notes
	item.next_service_on = _date(next_service_on)
	if not item.next_service_on and item.service_every_days > 0:
		item.next_service_on = add_days(
			getdate(item.get("last_service_on") or item.purchase_date or today()), item.service_every_days
		)

	posting = item.is_new() and cint(record_purchase) and item.purchase_cost > 0
	if posting:
		currency.assert_paise_safe(company)
		payment_mode = _payment_mode(payment_mode)
		bought_on = item.purchase_date or getdate(today())
		if bought_on > getdate(today()):
			frappe.throw("A purchase cannot be dated in the future.")
		# Recorded with no date: it was bought today, and the item should say so too.
		item.purchase_date = bought_on

	save_point = "equipment_save"
	frappe.db.savepoint(save_point)
	try:
		item.save(ignore_permissions=True)
		if posting:
			item.db_set(
				"purchase_expense",
				_post_expense(
					PURCHASE_CATEGORY if item.is_asset else GEAR_CATEGORY,
					item.purchase_cost,
					bought_on,
					payment_mode,
					item.vendor,
					item,
					f"Bought: {item.equipment_name} ({item.name})",
					company,
				),
				update_modified=False,
			)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return _one(item.name)


@frappe.whitelist()
def equipment_detail(equipment) -> dict:
	"""One item and everything that has happened to it, newest first: its purchase,
	each service and repair (paid or not), and its sale or retirement."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	item = _item(equipment)

	history = []
	if item.purchase_date or flt(item.purchase_cost) > 0:
		history.append(
			{
				"date": str(item.purchase_date) if item.purchase_date else None,
				"kind": "Purchase",
				"amount": flt(item.purchase_cost),
				"vendor": item.vendor,
				"notes": None
				if item.purchase_expense
				else "Already owned; not posted to the books from here",
				"expense": item.purchase_expense,
			}
		)
	logged = set()
	for visit in frappe.get_all(
		"Equipment Service",
		filters={"equipment": item.name},
		fields=["service_date", "kind", "amount", "vendor", "notes", "expense"],
		limit_page_length=0,
	):
		logged.add(visit.expense)
		history.append(
			{
				"date": str(visit.service_date),
				"kind": visit.kind,
				"amount": flt(visit.amount),
				"vendor": visit.vendor,
				"notes": visit.notes,
				"expense": visit.expense,
			}
		)
	# Money spent on it through the ordinary expense form, with no visit logged.
	for expense in frappe.get_all(
		"Expense",
		filters={"equipment": item.name, "docstatus": ["<", 2]},
		fields=["name", "date", "amount", "vendor", "notes"],
		limit_page_length=0,
	):
		if expense.name in logged or expense.name == item.purchase_expense:
			continue
		history.append(
			{
				"date": str(expense.date),
				"kind": "Repair",
				"amount": flt(expense.amount),
				"vendor": expense.vendor,
				"notes": expense.notes,
				"expense": expense.name,
			}
		)
	if item.status in (RETIRED, SOLD):
		history.append(
			{
				"date": str(item.retired_on) if item.retired_on else None,
				"kind": item.status,
				"amount": flt(item.sale_amount) if item.status == SOLD else 0.0,
				"vendor": None,
				"notes": item.status_notes,
				"expense": None,
			}
		)
	history.sort(key=lambda h: h["date"] or "", reverse=True)
	return {"item": _one(item.name), "history": history}


# --------------------------------------------------------------------------- #
# servicing, repairing, retiring
# --------------------------------------------------------------------------- #
@frappe.whitelist(methods=["POST"])
def log_service(
	equipment,
	kind="Service",
	amount=0,
	service_date=None,
	payment_mode="Cash",
	vendor=None,
	notes=None,
	next_service_on=None,
	back_in_use=1,
) -> dict:
	"""A service or a repair was done. Money spent is filed as ONE Expense under
	"Repairs and maintenance", tied to the item; a visit that cost nothing is logged
	all the same, because the next-service date moves either way."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	item = _item(equipment)
	if item.status not in HELD:
		frappe.throw(f"{item.equipment_name} has been {item.status.lower()}, so it cannot be serviced.")
	if kind not in KINDS:
		frappe.throw("Say whether this was a Service or a Repair.")
	amount = flt(amount, 2)
	if amount < 0:
		frappe.throw("The cost cannot be less than zero.")
	day = getdate(service_date or today())
	if day > getdate(today()):
		frappe.throw("A service cannot be dated in the future.")

	company = _company_or_throw()
	if amount > 0:
		currency.assert_paise_safe(company)
		payment_mode = _payment_mode(payment_mode)

	save_point = "equipment_service"
	frappe.db.savepoint(save_point)
	try:
		expense = None
		if amount > 0:
			expense = _post_expense(
				REPAIRS_CATEGORY,
				amount,
				day,
				payment_mode,
				vendor,
				item,
				f"{kind}: {item.equipment_name} ({item.name})" + (f". {notes}" if notes else ""),
				company,
			)
		frappe.get_doc(
			{
				"doctype": "Equipment Service",
				"equipment": item.name,
				"service_date": day,
				"kind": kind,
				"branch": item.branch,
				"amount": amount,
				"vendor": vendor,
				"expense": expense,
				"notes": notes,
			}
		).insert(ignore_permissions=True)

		if not item.last_service_on or day >= getdate(item.last_service_on):
			item.last_service_on = day
		given = _date(next_service_on)
		if given:
			item.next_service_on = given
		elif cint(item.service_every_days) > 0:
			item.next_service_on = add_days(day, cint(item.service_every_days))
		else:
			item.next_service_on = None
		if cint(back_in_use):
			item.status = IN_USE
		item.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return {"item": _one(item.name), "expense": expense}


@frappe.whitelist(methods=["POST"])
def set_status(equipment, status, on_date=None, sale_amount=0, payment_mode="Cash", notes=None) -> dict:
	"""Owner: take an item out for repair, put it back, retire it, or sell it.

	A sale brings the cash in against the fixed-asset ledger at the amount received.
	That is not income and never reaches the collected-cash read; whether the item
	went for more or less than it stood at in the books is for the accountant.
	"""
	permissions.require_role(permissions.GYM_OWNER)
	item = _item(equipment)
	if status not in STATUSES:
		frappe.throw(f"{status} is not a status. Use one of: {', '.join(STATUSES)}.")
	if item.status == SOLD:
		frappe.throw(f"{item.equipment_name} has been sold. That cannot be changed here.")

	day = getdate(on_date or today())
	if day > getdate(today()):
		frappe.throw("That date is in the future.")
	amount = flt(sale_amount, 2) if status == SOLD else 0.0
	if amount < 0:
		frappe.throw("The sale amount cannot be less than zero.")

	save_point = "equipment_status"
	frappe.db.savepoint(save_point)
	try:
		if status in HELD:
			item.retired_on = None
			item.status_notes = None
		else:
			item.retired_on = day
			item.status_notes = notes
		if status == SOLD:
			item.sale_amount = amount
			if amount > 0:
				if not cint(item.is_asset):
					frappe.throw(
						f"{item.equipment_name} is small gear that is not carried in the books, so there "
						"is nothing to post a sale against. Mark it Sold without an amount."
					)
				item.sale_journal_entry = _post_sale(item, amount, day, _payment_mode(payment_mode))
		item.status = status
		item.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	return _one(item.name)


def _post_sale(item, amount, day, payment_mode) -> str:
	"""Cash in, asset ledger down by the same amount. One balanced Journal Entry."""
	company = _company_or_throw()
	currency.assert_paise_safe(company)
	period_lock.assert_postable(day, company)
	cost_center = branch.branch_cost_center(item.branch, company)

	je = frappe.new_doc("Journal Entry")
	je.voucher_type = "Journal Entry"
	je.company = company
	je.posting_date = day
	je.user_remark = (
		f"Sale of equipment {item.name} ({item.equipment_name}). The asset ledger is credited with the "
		"amount received; any gain or loss against the value it stood at is for the accountant to post."
	)
	je.append(
		"accounts",
		{
			"account": payment_modes.paid_to_account(company, payment_mode),
			"debit_in_account_currency": amount,
			"cost_center": cost_center,
		},
	)
	je.append(
		"accounts",
		{"account": asset_ledger(company), "credit_in_account_currency": amount, "cost_center": cost_center},
	)
	je.insert(ignore_permissions=True)
	je.submit()
	return je.name


# --------------------------------------------------------------------------- #
# what is due
# --------------------------------------------------------------------------- #
def due_rows(branches=None) -> list[dict]:
	"""Items in use whose service is due (or overdue) or whose warranty is about to
	end, soonest first. No role gate — the scheduler reads this too."""
	on = getdate(today())
	horizon = add_days(on, ATTENTION_DAYS)
	rows = []
	for item in frappe.get_all(
		"Equipment",
		filters=branch_mod.filter_by_branch({"status": ["in", list(HELD)]}, branches),
		fields=["name", "equipment_name", "branch", "next_service_on", "warranty_until"],
		limit_page_length=0,
	):
		for reason, when, overdue_counts in (
			("Service due", item.next_service_on, True),
			("Warranty ends", item.warranty_until, False),
		):
			if not when:
				continue
			when = getdate(when)
			if when > horizon or (when < on and not overdue_counts):
				continue
			rows.append(
				{
					"name": item.name,
					"equipment_name": item.equipment_name,
					"branch": item.branch,
					"reason": reason,
					"on_date": str(when),
					"days": (when - on).days,
				}
			)
	rows.sort(key=lambda r: (r["on_date"], r["equipment_name"]))
	return rows


@frappe.whitelist()
def equipment_due(branch=None) -> dict:
	"""What needs a word this fortnight: services due or overdue, warranties ending.
	``days`` is negative for something already overdue."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	rows = due_rows(branch_mod.scope(branch))
	return {"rows": rows, "count": len(rows)}


def _reminders_enabled() -> bool:
	"""On unless switched off — and "never saved" means on (a Single hands back 0, not
	the field's default, for a setting nobody has touched)."""
	stored = frappe.db.sql(
		"SELECT value FROM `tabSingles` WHERE doctype = %s AND field = %s",
		("Business Settings", "equipment_reminders_enabled"),
	)
	return bool(cint(stored[0][0])) if stored and stored[0][0] is not None else True


def notify_equipment_due():
	"""Daily scheduler hook: ONE in-app notification per owner/staff user listing
	equipment that needs attention. Idempotent (one digest per user per day), opt-out
	via equipment_reminders_enabled. No email/SMS is sent."""
	from netgainz.net_gainz.operations import renewals

	if not _reminders_enabled():
		return None
	rows = due_rows()
	if not rows:
		return None

	on = getdate(today())
	subject = f"{len(rows)} equipment reminder(s): services due or warranties ending"
	body = "<br>".join(f"{r['equipment_name']}: {r['reason'].lower()} {r['on_date']}" for r in rows[:20])

	created = 0
	for user in renewals._owner_users():
		if frappe.db.exists(
			"Notification Log",
			{"for_user": user, "subject": subject, "creation": [">=", str(on)]},
		):
			continue
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": user,
				"type": "Alert",
				"subject": subject,
				"email_content": body,
				"document_type": "Equipment",
			}
		).insert(ignore_permissions=True)
		created += 1

	frappe.logger("netgainz").info(f"Equipment reminders: {len(rows)} flagged, notified {created} user(s)")
	return {"due": len(rows), "notified": created}
