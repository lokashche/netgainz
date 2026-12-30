# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Something bought, held in stock and sold: a backdrop, a stage light, a drum of
chemical. Unlike a Shop Product, the ERPNext Item behind it is a real STOCK item, so
what is unsold is an asset at its cost and a sale takes that cost out with it."""

import frappe
from frappe.model.document import Document
from frappe.utils import flt

from netgainz.net_gainz.doctype.shop_product.shop_product import billable_tax_rates


class GoodsItem(Document):
	def validate(self):
		self.goods_name = (self.goods_name or "").strip()
		if not self.goods_name:
			frappe.throw("Enter an item name.")
		if flt(self.sell_price) < 0:
			frappe.throw("The selling price cannot be negative.")
		self.gst_rate = flt(self.gst_rate)
		rates = billable_tax_rates()
		if self.gst_rate not in rates and (self.gst_rate or rates):
			allowed = ", ".join(f"{rate:g}%" for rate in rates) or "0%"
			frappe.throw(
				f"A GST rate of {self.gst_rate:g}% is not set up for this business. Available rates: {allowed}."
			)
