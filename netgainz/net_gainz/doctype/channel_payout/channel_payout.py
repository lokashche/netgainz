# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One payout from a booking app: what reached the bank, and what the app kept.

A record of something already posted — the bank transfer and the commission expense
it links to were made in the same action (``operations.channels.record_payout``). So
its money cannot be edited afterwards and it cannot be deleted: either would leave
this page saying one thing and the books another. A note or the reference may still
be corrected.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import flt

# What the books were posted from.
POSTED_FIELDS = ("channel", "payout_date", "received", "fees", "gross", "expense", "payment_entry")


class ChannelPayout(Document):
	def validate(self):
		if flt(self.received) <= 0:
			frappe.throw("How much reached the bank? The amount must be greater than zero.")
		if flt(self.fees) < 0:
			frappe.throw("What the app kept cannot be less than zero.")
		self.gross = flt(flt(self.received) + flt(self.fees), 2)
		if not self.is_new() and any(self.has_value_changed(field) for field in POSTED_FIELDS):
			frappe.throw(
				"A payout that is in the books cannot be changed. "
				"If it was entered wrongly, ask for it to be reversed."
			)

	def on_trash(self):
		if self.payment_entry or self.expense:
			frappe.throw("A payout that is in the books cannot be deleted.")
