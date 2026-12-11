# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""A Booking Channel is an app customers book and pay through — the customer pays the
app, and the app pays the business later, less its cut.

That makes the app a third party holding the business's money, and the books need
somewhere honest to keep that fact. Saving a channel provisions it silently (the
owner never opens the accounting screens):

* a **Mode of Payment** named exactly like the channel, so "paid in the app" is just
  another way of paying and every existing payment path can take it;
* a **held ledger** ("<name> - held"), mapped as that mode's account. Money paid in
  the app lands here, NOT in the bank — it is not in the bank yet. Its balance is
  what the app owes the business today;
* one shared **Expense Category**, "Booking app commission", tagged Pass-Through, so
  the app's cut comes off Real Revenue instead of looking like an operating cost.

The held ledger is a Bank-type account so a Payment Entry can pay into and out of it,
but it is never the company's default bank account, and ``payment_modes`` will not
adopt it as one.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import flt

from netgainz.net_gainz.accounting import payment_modes
from netgainz.net_gainz.profit_first import accounts as pf_accounts

COMMISSION_CATEGORY = "Booking app commission"
HELD_SUFFIX = " - held"


def held_account_name(channel_name: str) -> str:
	return f"{channel_name}{HELD_SUFFIX}"


def _existing_held_account(channel_name, company) -> str | None:
	return frappe.db.get_value(
		"Account",
		{"company": company, "account_name": held_account_name(channel_name), "is_group": 0},
		"name",
	)


def ensure_held_account(channel_name, company) -> str:
	"""Find or create the ledger for money the app is holding. Idempotent."""
	account = _existing_held_account(channel_name, company)
	if account:
		return account
	# The real bank first. A fresh company has no bank ledger at all, and
	# payment_modes adopts the oldest one it finds as the default bank account —
	# that must never be a ledger of money the business has not received.
	if not frappe.get_cached_value("Company", company, "default_bank_account"):
		payment_modes._ensure_default_bank_account(company)
	parent = frappe.db.get_value(
		"Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name"
	) or frappe.db.get_value(
		"Account", {"company": company, "account_name": "Current Assets", "is_group": 1}, "name"
	)
	if not parent:
		frappe.throw("The books have no place for bank accounts yet. Finish setting up the business first.")
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": held_account_name(channel_name),
				"parent_account": parent,
				"company": company,
				"account_type": "Bank",
				"is_group": 0,
				"account_currency": frappe.get_cached_value("Company", company, "default_currency"),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def ensure_commission_category(company) -> str:
	"""The one category every app's cut is filed under, with its ledger. Idempotent."""
	from netgainz.net_gainz.doctype.expense.expense import _provision_category_account

	if not frappe.db.exists("Expense Category", COMMISSION_CATEGORY):
		frappe.get_doc(
			{
				"doctype": "Expense Category",
				"category_name": COMMISSION_CATEGORY,
				"pf_bucket": "Pass-Through",
				"description": "What booking apps keep from the bookings they bring. Comes off Real Revenue.",
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_value("Expense Category", COMMISSION_CATEGORY, "expense_account"):
		_provision_category_account(COMMISSION_CATEGORY, company)
	return COMMISSION_CATEGORY


class BookingChannel(Document):
	def validate(self):
		self.channel_name = (self.channel_name or "").strip()
		if not self.channel_name:
			frappe.throw("Give the booking app a name.")
		if self.channel_name.lower() in {mode.lower() for mode in payment_modes.PAYMENT_MODES}:
			frappe.throw(
				f"{self.channel_name} is already a way of paying. "
				'Give the booking app its own name, like "Turf Town".'
			)
		if not 0 <= flt(self.commission_percent) < 100:
			frappe.throw("The app's cut must be between 0 and 100 percent.")
		if self.is_new() and frappe.db.exists("Booking Channel", self.channel_name):
			frappe.throw(f"There is already a booking app called {self.channel_name}.")

		company = pf_accounts.default_company()
		if not company:
			frappe.throw("Set up the business before adding a booking app.")
		# A payment mode of that name which is not this channel's own (ERPNext ships
		# "Cheque", "Credit Card", "Wire Transfer" ...) would be silently re-pointed at
		# the held ledger, and every payment taken with it would go astray.
		if (
			self.is_new()
			and frappe.db.exists("Mode of Payment", self.channel_name)
			and not _existing_held_account(self.channel_name, company)
		):
			frappe.throw(f"There is already a way of paying called {self.channel_name}. Pick another name.")

	def before_save(self):
		if frappe.flags.in_install:
			return
		company = pf_accounts.default_company()
		self.clearing_account = ensure_held_account(self.channel_name, company)
		payment_modes._ensure_mode_of_payment(self.channel_name)
		payment_modes._set_company_account(self.channel_name, company, self.clearing_account)
		self.mode_of_payment = self.channel_name
		self.expense_category = ensure_commission_category(company)

	def on_trash(self):
		if frappe.db.exists("Facility Booking", {"channel": self.name}) or frappe.db.exists(
			"Channel Payout", {"channel": self.name}
		):
			frappe.throw(
				f"{self.channel_name} has bookings or payouts on record and cannot be deleted. "
				"Switch it off instead."
			)
