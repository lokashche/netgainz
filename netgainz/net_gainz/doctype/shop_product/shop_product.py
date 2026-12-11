# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Something sold from the shop — a bottle of water, a protein shake, a snack.

The selling price is the price on the label: what the customer hands over, GST
included, always. How much of it is GST is the product's own rate, because a fridge
holds things taxed differently (packaged water and an energy drink do not carry the
same rate). ERPNext bills each invoice line at its own rate through an **Item Tax
Template**; India Compliance ships one per standard rate for every company, and this
file is where a product's percentage is matched to the template that bills it. A rate
with no template cannot be billed, so it is refused here rather than at the counter.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

from netgainz.net_gainz.doctype.session_pack.session_pack import DEFAULT_HSN_SAC
from netgainz.net_gainz.profit_first import accounts as pf_accounts

TAXABLE = "Taxable"
# Which zero-rate template a 0% product takes, in order of preference.
ZERO_RATED = ("Nil-Rated", "Exempted", "Non-GST")


def _templates(company) -> list:
	"""The company's usable Item Tax Templates, with the GST fields India Compliance
	adds to them. Empty when the site has none (not an India Compliance company)."""
	meta = frappe.get_meta("Item Tax Template")
	if not company or not (meta.has_field("gst_rate") and meta.has_field("gst_treatment")):
		return []
	return frappe.get_all(
		"Item Tax Template",
		filters={"company": company, "disabled": 0},
		fields=["name", "gst_rate", "gst_treatment"],
		order_by="gst_rate asc, name asc",
		limit_page_length=0,
	)


def billable_tax_rates(company=None) -> list[float]:
	"""The GST percentages this business can actually put on an invoice line."""
	rates = set()
	for template in _templates(company or pf_accounts.default_company()):
		if template.gst_treatment == TAXABLE and flt(template.gst_rate) > 0:
			rates.add(flt(template.gst_rate))
		elif template.gst_treatment in ZERO_RATED:
			rates.add(0.0)
	return sorted(rates)


def item_tax_template(rate, company=None) -> str | None:
	"""The template that bills ``rate`` percent, or ``None`` when there is none."""
	templates = _templates(company or pf_accounts.default_company())
	if flt(rate) > 0:
		for template in templates:
			if template.gst_treatment == TAXABLE and abs(flt(template.gst_rate) - flt(rate)) < 0.001:
				return template.name
		return None
	for treatment in ZERO_RATED:
		for template in templates:
			if template.gst_treatment == treatment:
				return template.name
	return None


class ShopProduct(Document):
	def validate(self):
		self.product_name = (self.product_name or "").strip()
		if not self.product_name:
			frappe.throw("Give the product a name.")
		if flt(self.sell_price) <= 0:
			frappe.throw("Set a selling price greater than zero.")
		if flt(self.cost_price) < 0:
			frappe.throw("The cost price cannot be less than zero.")
		if cint(self.low_stock_at) < 0:
			frappe.throw("The low-stock warning cannot be less than zero.")

		self.gst_rate = flt(self.gst_rate)
		rates = billable_tax_rates()
		if self.gst_rate not in rates and (self.gst_rate or rates):
			if rates:
				allowed = ", ".join(f"{rate:g}" for rate in rates)
				frappe.throw(
					f"This business can bill GST at {allowed} percent. {self.gst_rate:g} is not one of them."
				)
			frappe.throw("This business is not set up to charge GST, so leave the GST at 0.")

		# HSN is mandatory to bill at all (india_compliance requires it on a sales
		# Item) — defaulted the way plans and packs are, so a product can never be
		# silently unsellable. The owner's accountant can put the right code in later.
		if not self.gst_hsn_code:
			self.gst_hsn_code = (
				frappe.db.get_single_value("Business Settings", "default_hsn_sac") or DEFAULT_HSN_SAC
			)
