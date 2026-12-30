# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What a customer ordered: promised when it is confirmed, sold when it is delivered.

The record keeps who, what and when. What was paid, what is owed and what it earned
are read from the books (see ``operations.orders``), so they can never drift."""

import frappe
from frappe.model.document import Document
from frappe.utils import flt

CONFIRMED = "Confirmed"
DELIVERED = "Delivered"
CANCELLED = "Cancelled"


class CustomerOrder(Document):
	def validate(self):
		if not self.items:
			frappe.throw("Add at least one item to the order.")
		for row in self.items:
			row.amount = flt(flt(row.qty) * flt(row.rate), 2)
		if not self.is_new() and not self.flags.by_order_action:
			frappe.throw(
				"A confirmed order cannot be edited directly. Use the actions on the order."
			)

	def on_trash(self):
		if self.sales_order:
			frappe.throw("This order has accounting entries and cannot be deleted.")
