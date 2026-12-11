# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Stock that came in, and what it cost. The cost is filed as one Pass-Through
Expense, so Real Revenue from the shop is the margin, not the takings."""

import frappe
from frappe.model.document import Document
from frappe.utils import flt, today


class ShopPurchase(Document):
	def validate(self):
		if not self.posting_date:
			self.posting_date = today()
		for row in self.get("items") or []:
			row.amount = flt(flt(row.qty) * flt(row.unit_cost), 2)
		self.total = flt(sum(flt(row.amount) for row in self.get("items") or []), 2)

	def on_trash(self):
		if self.expense:
			frappe.throw("This stock-in has an expense in the books and cannot be deleted.")
