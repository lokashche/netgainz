# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One visit to a piece of equipment: a routine service or a repair.

Its own record, rather than a line read off the expenses, because a service that
cost nothing still happened — the owner's own staff oiled the treadmill belt — and
the next-service date moves all the same. When money was spent, the Expense it was
filed as is linked here.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import flt, today

KINDS = ("Service", "Repair")


class EquipmentService(Document):
	def validate(self):
		if self.kind not in KINDS:
			frappe.throw(f"{self.kind} is not a kind of visit. Use Service or Repair.")
		if flt(self.amount) < 0:
			frappe.throw("The cost cannot be less than zero.")
		if not self.service_date:
			self.service_date = today()
