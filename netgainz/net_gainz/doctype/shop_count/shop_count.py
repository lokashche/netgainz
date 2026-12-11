# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""A count of what is left in the fridge or machine, and the money taken out of it.
What is missing was either sold or lost; the count is where that is decided."""

import frappe
from frappe.model.document import Document
from frappe.utils import today


class ShopCount(Document):
	def validate(self):
		if not self.posting_date:
			self.posting_date = today()

	def on_trash(self):
		if self.shop_sale:
			frappe.throw("This count posted a sale to the books and cannot be deleted.")
