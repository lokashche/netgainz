# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One line of the shop's stock log.

Stock on hand is never a number kept on the product: it is the SUM of these lines
(plus for stock coming in, minus for stock going out). A figure that is added up can
always be explained line by line, and cannot drift the way a counter that is nudged
up and down does. So the log is only ever added to — a mistake is put right with a
Correction line, not by editing history.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import flt, today

KINDS = ("Stock In", "Sale", "Counted Sale", "Loss", "Correction")


class ShopStockEntry(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw("The stock log is not edited. Enter a correction instead.")
		if self.kind not in KINDS:
			frappe.throw(f"{self.kind} is not a kind of stock movement.")
		if not flt(self.qty):
			frappe.throw("A stock movement needs a quantity.")
		if not self.posting_date:
			self.posting_date = today()
