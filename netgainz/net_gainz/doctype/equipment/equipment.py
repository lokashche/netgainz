# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Something the business owns and uses — a treadmill, a floodlight, a set of goal
posts, a bag of footballs.

Named Equipment because ERPNext already has an ``Asset``, and this is deliberately
not that: no depreciation schedule runs and nothing is posted to write an item down.
The method and the rates are the accountant's call. What is kept here is what an
owner actually asks about a machine — what did it cost, when is it next due a
service, what has it cost to keep running, and roughly when will it need replacing.

Two things are guarded, because the books already know them:

* once the purchase has been recorded from here (``purchase_expense``), its cost,
  date and whether it is carried in the books cannot be edited on the item alone —
  the Expense would go on saying something else;
* an item with any history in the books cannot be deleted. It is retired instead.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

IN_USE = "In use"
UNDER_REPAIR = "Under repair"
RETIRED = "Retired"
SOLD = "Sold"
STATUSES = (IN_USE, UNDER_REPAIR, RETIRED, SOLD)

# What the purchase Expense was posted from.
PURCHASE_FIELDS = ("purchase_cost", "purchase_date", "is_asset")


class Equipment(Document):
	def validate(self):
		self.equipment_name = (self.equipment_name or "").strip()
		if not self.equipment_name:
			frappe.throw("Give it a name.")
		self.category = (self.category or "").strip() or None
		self.quantity = cint(self.quantity) or 1
		if self.quantity < 1:
			frappe.throw("The quantity must be at least one.")
		if flt(self.purchase_cost) < 0:
			frappe.throw("The cost cannot be less than zero.")
		if flt(self.useful_life_years) < 0:
			frappe.throw("The expected life cannot be less than zero.")
		if cint(self.service_every_days) < 0:
			frappe.throw("The service interval cannot be less than zero.")
		self.status = self.status or IN_USE
		if self.status not in STATUSES:
			frappe.throw(f"{self.status} is not a status. Use one of: {', '.join(STATUSES)}.")

		before = self.get_doc_before_save()
		if before and before.get("purchase_expense"):
			if any(self.has_value_changed(field) for field in PURCHASE_FIELDS):
				frappe.throw(
					"This purchase is already in the books, so its cost and date cannot be "
					"changed here. Correct the expense instead."
				)

	def on_trash(self):
		if (
			self.purchase_expense
			or self.sale_journal_entry
			or frappe.db.exists("Expense", {"equipment": self.name, "docstatus": ["<", 2]})
			or frappe.db.exists("Equipment Service", {"equipment": self.name})
		):
			frappe.throw(
				f"{self.equipment_name} has a history in the books and cannot be deleted. Retire it instead."
			)
