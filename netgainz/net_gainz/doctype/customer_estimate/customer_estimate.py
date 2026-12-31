# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""A price given to a customer, or a sale somebody began and has not finished.

Neither holds stock nor touches the accounts: it becomes a Customer Order when it is
turned into an order or an invoice (see ``operations.estimates``)."""

from frappe.model.document import Document
from frappe.utils import flt

DRAFT, OPEN, CONVERTED, CLOSED = "Draft", "Open", "Converted", "Closed"


class CustomerEstimate(Document):
	def validate(self):
		for row in self.items:
			row.amount = flt(flt(row.qty) * flt(row.rate), 2)
