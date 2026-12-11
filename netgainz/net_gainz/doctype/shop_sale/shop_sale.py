# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What was sold from the shop in one go — over the counter, or worked out from a
stock count of a fridge or machine. The money is on the Sales Invoice it points at."""

import frappe
from frappe.model.document import Document
from frappe.utils import flt, today


class ShopSale(Document):
	def validate(self):
		if not self.posting_date:
			self.posting_date = today()
		for row in self.get("items") or []:
			row.amount = flt(flt(row.qty) * flt(row.rate), 2)

	def on_trash(self):
		if self.sales_invoice:
			frappe.throw("This sale has an invoice in the books and cannot be deleted.")
