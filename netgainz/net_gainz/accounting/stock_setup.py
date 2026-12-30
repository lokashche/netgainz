# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What ERPNext needs before it can hold stock, made silently on first use.

The owner never hears the word "warehouse". Goods live in one hidden warehouse, their
sales post to their own income account (cost centers already mean branches, so they
cannot also tell goods from memberships), and stock is carried in the books at cost.
"""

import frappe

from netgainz.net_gainz.profit_first import accounts as pf_accounts

WAREHOUSE = "Goods"
SALES_ACCOUNT = "Goods Sales"


def ensure(company) -> frappe._dict:
	"""``{warehouse, income_account, cost_account}`` for ``company``. Idempotent."""
	# Without this an expense stays out of the ledger and the books overstate profit.
	if not frappe.db.get_single_value("Business Settings", "expense_post_to_ledger"):
		frappe.db.set_single_value("Business Settings", "expense_post_to_ledger", 1)
	doc = frappe.get_cached_doc("Company", company)
	if not doc.enable_perpetual_inventory or not doc.default_inventory_account:
		frappe.throw("The books are not set up to hold stock yet. Finish setting up the business first.")
	return frappe._dict(
		warehouse=_warehouse(company),
		income_account=pf_accounts._ensure_account(
			SALES_ACCOUNT, pf_accounts._find_group(company, "Direct Income", "Income"), company
		),
		cost_account=doc.default_expense_account,
	)


def _warehouse(company) -> str:
	found = frappe.db.get_value("Warehouse", {"warehouse_name": WAREHOUSE, "company": company, "is_group": 0})
	if found:
		return found
	doc = frappe.new_doc("Warehouse")
	doc.warehouse_name = WAREHOUSE
	doc.company = company
	doc.parent_warehouse = frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["in", ["", None]]}
	)
	doc.insert(ignore_permissions=True)
	return doc.name
