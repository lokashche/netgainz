# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What a business puts on its bills: logo, contact, bank account, UPI ID, a closing line.

Kept in Business Settings, so every kind of business has the same place for it.
"""

import base64
import io
import re
from urllib.parse import quote

import frappe

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.operations import photos
from netgainz.net_gainz.operations.bookings import _company_or_throw

SETTINGS = "Business Settings"
FIELDS = (
	"bill_upi_id",
	"bill_account_name",
	"bill_account_number",
	"bill_ifsc",
	"bill_bank_name",
	"bill_note",
)


@frappe.whitelist()
def details() -> dict:
	"""Owner: everything the bill says about the business."""
	permissions.require_role(permissions.GYM_OWNER)
	company = frappe.db.get_value(
		"Company", _company_or_throw(), ["name", "gstin", "phone_no", "email"], as_dict=True
	)
	settings = frappe.get_cached_doc(SETTINGS)
	return {
		"name": company.name,
		"gstin": company.gstin,
		"phone": company.phone_no or "",
		"email": company.email or "",
		"logo": _data_url(settings.get("bill_logo")),
		**{f.removeprefix("bill_"): settings.get(f) or "" for f in FIELDS},
	}


@frappe.whitelist(methods=["POST"])
def save_details(
	phone="",
	email="",
	upi_id="",
	account_name="",
	account_number="",
	ifsc="",
	bank_name="",
	note="",
	logo=None,
	remove_logo=0,
) -> dict:
	"""Owner: change them. Bills show the new details from then on. ``logo`` is a new picture."""
	permissions.require_role(permissions.GYM_OWNER)
	phone, email, upi_id, account_name, bank_name, note = (
		" ".join((v or "").split()) for v in (phone, email, upi_id, account_name, bank_name, note)
	)
	account_number = re.sub(r"[\s-]", "", account_number or "")
	ifsc = re.sub(r"\s", "", ifsc or "").upper()
	if email and not frappe.utils.validate_email_address(email):
		frappe.throw("That email address is not right. Check it.")
	if upi_id and not re.fullmatch(r"[\w.\-]{2,256}@[A-Za-z][A-Za-z0-9]{1,64}", upi_id, re.ASCII):
		frappe.throw("That UPI ID is not right. It looks like name@bank.")
	bank = (account_name, account_number, ifsc, bank_name)
	if any(bank):
		if not all(bank):
			frappe.throw("Fill in all four bank details, or leave all four empty.")
		if not re.fullmatch(r"[0-9]{6,18}", account_number):
			frappe.throw("That account number is not right. It has 6 to 18 digits.")
		if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
			frappe.throw("That IFSC code is not right. It has 11 letters and digits, like ABCD0123456.")
	if len(note) > 200:
		frappe.throw("Keep the closing line under 200 letters.")

	save_point = "business_details"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			frappe.db.set_value("Company", _company_or_throw(), {"phone_no": phone, "email": email})
			values = {
				"bill_upi_id": upi_id,
				"bill_account_name": account_name,
				"bill_account_number": account_number,
				"bill_ifsc": ifsc,
				"bill_bank_name": bank_name,
				"bill_note": note,
			}
			if logo:
				values["bill_logo"] = photos.save(
					SETTINGS, SETTINGS, "bill_logo", logo, 600, see_through=True
				)
			elif frappe.utils.cint(remove_logo):
				photos.clear_old(SETTINGS, SETTINGS, "bill_logo")
				values["bill_logo"] = None
			for field, value in values.items():
				frappe.db.set_single_value(SETTINGS, field, value)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	frappe.clear_document_cache(SETTINGS, SETTINGS)
	return details()


def _data_url(logo) -> str | None:
	content = photos.read(logo)
	return f"data:image/png;base64,{base64.b64encode(content).decode()}" if content else None


def on_bill(name, number, balance) -> dict:
	"""The part of a bill that is about the business. The UPI code asks for exactly what is
	still owed, so it is left out once the bill is paid."""
	s = frappe.get_cached_doc(SETTINGS)
	upi = s.get("bill_upi_id") if balance > 0.005 else None
	return {
		"logo": _data_url(s.get("bill_logo")),
		"bank": {
			"name": s.get("bill_account_name"),
			"number": s.get("bill_account_number"),
			"ifsc": s.get("bill_ifsc"),
			"bank": s.get("bill_bank_name"),
		}
		if s.get("bill_account_number")
		else None,
		"upi": {"id": upi, "code": _code(upi_link(upi, name, number, balance))} if upi else None,
		"note": s.get("bill_note") or "Thank you for your business.",
	}


def upi_link(upi_id, name, number, amount) -> str:
	return f"upi://pay?pa={quote(upi_id, safe='@.-_')}&pn={quote(name)}&am={amount:.2f}&cu=INR&tn={quote(number)}"


def _code(text) -> str:
	"""``text`` as a scannable square, for an ``img``."""
	import pyqrcode

	out = io.BytesIO()
	pyqrcode.create(text, error="M").png(out, scale=6, quiet_zone=2)
	return f"data:image/png;base64,{base64.b64encode(out.getvalue()).decode()}"
