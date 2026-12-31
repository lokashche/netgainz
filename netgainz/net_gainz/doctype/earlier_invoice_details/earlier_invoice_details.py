# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What the business put on its invoices until the owner changed it. Invoices made before
then still show it. See ``operations.business``."""

from frappe.model.document import Document


class EarlierInvoiceDetails(Document):
	pass
