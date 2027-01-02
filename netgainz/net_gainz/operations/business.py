# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""What a business puts on its bills: logo, contact, bank account, UPI ID, a closing line.

Kept in Business Settings, so every kind of business has the same place for it.

An invoice already made keeps the logo, phone, email and closing line it was made with,
unless the owner says to use the new ones on it too. Where to pay is always today's: money
still due must not go to an old account.
"""

import base64
import io
import re
from urllib.parse import quote

import frappe

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import billing
from netgainz.net_gainz.operations import goods, photos
from netgainz.net_gainz.operations.bookings import _company_or_throw

SETTINGS = "Business Settings"
EARLIER = "Earlier Invoice Details"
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
	address = _address(company.name)
	changed = _changed_last()
	return {
		"name": company.name,
		"gstin": company.gstin,
		"phone": company.phone_no or "",
		"email": company.email or "",
		"address": {"line": address.address_line1, "city": address.city, "pincode": address.pincode}
		if address
		else {"line": "", "city": "", "pincode": ""},
		"logo": _data_url(settings.get("bill_logo")),
		"hsn_digits": goods.hsn_digits(),
		"short_hsn": goods.with_short_hsn(),
		"made": _made(),
		"earlier": _made(changed) if changed else 0,
		**{f.removeprefix("bill_"): settings.get(f) or "" for f in FIELDS},
	}


@frappe.whitelist(methods=["POST"])
def save_hsn_digits(digits) -> dict:
	"""Owner: 4, 6 or 8 digits at least in an HSN code. India Compliance checks every sales
	invoice too; it counts services like goods, so it is never asked for more than their 6."""
	permissions.require_role(permissions.GYM_OWNER)
	digits = frappe.utils.cint(digits)
	if digits not in (4, 6, 8):
		frappe.throw("Select 4, 6 or 8 digits.")
	frappe.db.set_single_value(SETTINGS, "hsn_digits", digits)
	frappe.db.set_single_value("GST Settings", "validate_hsn_code", 1)
	frappe.db.set_single_value("GST Settings", "min_hsn_digits", str(min(digits, 6)))
	frappe.clear_document_cache(SETTINGS, SETTINGS)
	frappe.clear_document_cache("GST Settings", "GST Settings")
	return details()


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
	address=None,
	update_existing=0,
) -> dict:
	"""Owner: change them. Invoices show the new details from then on, and with
	``update_existing`` those already made do too. ``logo`` is a new picture; ``address`` is
	``{line, city, pincode}``, left as it is when not given."""
	permissions.require_role(permissions.GYM_OWNER)
	phone, email, upi_id, account_name, bank_name, note = (
		" ".join((v or "").split()) for v in (phone, email, upi_id, account_name, bank_name, note)
	)
	account_number = re.sub(r"[\s-]", "", account_number or "")
	ifsc = re.sub(r"\s", "", ifsc or "").upper()
	if email and not frappe.utils.validate_email_address(email):
		frappe.throw("Enter a valid email address.")
	if upi_id and not re.fullmatch(r"[\w.\-]{2,256}@[A-Za-z][A-Za-z0-9]{1,64}", upi_id, re.ASCII):
		frappe.throw("Enter a valid UPI ID, for example name@bank.")
	bank = (account_name, account_number, ifsc, bank_name)
	if any(bank):
		if not all(bank):
			frappe.throw("Enter all four bank details, or leave all four blank.")
		if not re.fullmatch(r"[0-9]{6,18}", account_number):
			frappe.throw("Enter a valid account number (6 to 18 digits).")
		if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
			frappe.throw("Enter a valid 11-character IFSC code, for example ABCD0123456.")
	if len(note) > 200:
		frappe.throw("The footer note cannot be longer than 200 characters.")

	remove_logo = frappe.utils.cint(remove_logo)
	save_point = "business_details"
	frappe.db.savepoint(save_point)
	try:
		with billing._as_engine():
			if frappe.utils.cint(update_existing):
				for name in frappe.get_all(EARLIER, pluck="name"):
					# With the logo that was kept for it.
					frappe.delete_doc(EARLIER, name, ignore_permissions=True, delete_permanently=True)
			else:
				_keep(phone, email, note, bool(logo), bool(remove_logo))
			frappe.db.set_value("Company", _company_or_throw(), {"phone_no": phone, "email": email})
			if address is not None:
				_save_address(_company_or_throw(), address)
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
			elif remove_logo:
				photos.clear_old(SETTINGS, SETTINGS, "bill_logo")
				values["bill_logo"] = None
			for field, value in values.items():
				frappe.db.set_single_value(SETTINGS, field, value)
	except Exception:
		frappe.db.rollback(save_point=save_point)
		raise
	frappe.clear_document_cache(SETTINGS, SETTINGS)
	return details()


def _now(company) -> frappe._dict:
	about = frappe.db.get_value("Company", company, ["phone_no", "email"], as_dict=True)
	s = frappe.get_cached_doc(SETTINGS)
	return frappe._dict(
		phone=about.phone_no, email=about.email, logo=s.get("bill_logo"), note=s.get("bill_note")
	)


def _at(company, when) -> frappe._dict:
	"""``{phone, email, logo, note}`` as they were at ``when``."""
	kept = frappe.db.sql(
		f"SELECT phone, email, logo, note FROM `tab{EARLIER}` WHERE until > %s ORDER BY until LIMIT 1",
		when,
		as_dict=True,
	)
	return kept[0] if kept else _now(company)


def _changed_last():
	"""When the details were last changed with the old ones kept for what was made before."""
	return frappe.db.sql(f"SELECT MAX(until) FROM `tab{EARLIER}`")[0][0]


def _made(before=None) -> int:
	"""How many invoices and estimates there are, or were made ``before`` a time."""
	return frappe.db.sql(
		"""SELECT
			(SELECT COUNT(*) FROM `tabCustomer Order` o INNER JOIN `tabSales Invoice` si
				ON si.name = o.sales_invoice WHERE %(before)s IS NULL OR si.creation < %(before)s)
			+ (SELECT COUNT(*) FROM `tabCustomer Estimate`
				WHERE status != 'Draft' AND (%(before)s IS NULL OR IFNULL(given_at, creation) < %(before)s))""",
		{"before": before},
	)[0][0]


def _keep(phone, email, note, new_logo, drop_logo) -> None:
	"""Before they change: put aside the ones in use, for the invoices made with them."""
	now = _now(_company_or_throw())
	same = (now.phone or "", now.email or "", now.note or "") == (phone, email, note)
	if (same and not (new_logo or (drop_logo and now.logo))) or not _made():
		return
	kept = frappe.get_doc({"doctype": EARLIER, "until": frappe.utils.now_datetime(), **now})
	kept.insert(ignore_permissions=True)
	if new_logo or drop_logo:
		# The picture stays with them; saving a new one deletes what is left on the settings.
		frappe.db.set_value(
			"File",
			{
				"attached_to_doctype": SETTINGS,
				"attached_to_name": SETTINGS,
				"attached_to_field": "bill_logo",
			},
			{"attached_to_doctype": EARLIER, "attached_to_name": kept.name, "attached_to_field": "logo"},
			update_modified=False,
		)


def _address(company) -> frappe._dict | None:
	from frappe.contacts.doctype.address.address import get_default_address

	name = get_default_address("Company", company)
	return name and frappe.db.get_value(
		"Address", name, ["name", "address_line1", "city", "state", "pincode", "gstin"], as_dict=True
	)


def _save_address(company, address) -> None:
	"""Where the business is, for its invoices. A changed one is a new record, so invoices
	already made keep the address they were made with."""
	from netgainz.net_gainz.operations import orders, parties

	address = frappe.parse_json(address) if isinstance(address, str) else address or {}
	line, city, pincode = (" ".join((address.get(k) or "").split()) for k in ("line", "city", "pincode"))
	old = _address(company)
	if not any((line, city, pincode)) and not old:
		return
	if not all((line, city, pincode)):
		frappe.throw("Enter the business address, city and PIN code.")
	gstin = frappe.db.get_value("Company", company, "gstin") or ""
	# "supplier": the state comes from the GSTIN, or the PIN code when there is none.
	state = parties._state("supplier", gstin, pincode)
	orders._check_pincode(pincode, state)
	new = {
		"address_line1": line,
		"city": city,
		"state": state,
		"pincode": pincode,
		"gstin": gstin or None,
	}
	if old:
		if all((old[k] or None) == v for k, v in new.items()):
			return
		orders.retire_address(old.name)
	frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": company,
			"address_type": "Billing",
			**new,
			"country": "India",
			"gst_category": "Registered Regular" if gstin else "Unregistered",
			"is_primary_address": 1,
			"is_your_company_address": 1,
			"links": [{"link_doctype": "Company", "link_name": company}],
		}
	).insert()


def _data_url(logo) -> str | None:
	content = photos.read(logo)
	return f"data:image/png;base64,{base64.b64encode(content).decode()}" if content else None


def on_bill(name, number, balance, when) -> dict:
	"""The part of a bill that is about the business, for one made at ``when``. The UPI code
	asks for exactly what is still owed, so it is left out once the bill is paid."""
	s, then = frappe.get_cached_doc(SETTINGS), _at(name, when)
	upi = s.get("bill_upi_id") if balance > 0.005 else None
	return {
		"logo": _data_url(then.logo),
		"contact": " · ".join(x for x in (then.phone and f"Phone {then.phone}", then.email) if x),
		"bank": {
			"name": s.get("bill_account_name"),
			"number": s.get("bill_account_number"),
			"ifsc": s.get("bill_ifsc"),
			"bank": s.get("bill_bank_name"),
		}
		if s.get("bill_account_number")
		else None,
		"upi": {"id": upi, "code": _code(upi_link(upi, name, number, balance))} if upi else None,
		"note": then.note or "Thank you for your business.",
	}


def upi_link(upi_id, name, number, amount) -> str:
	return f"upi://pay?pa={quote(upi_id, safe='@.-_')}&pn={quote(name)}&am={amount:.2f}&cu=INR&tn={quote(number)}"


def _code(text) -> str:
	"""``text`` as a scannable square, for an ``img``."""
	import pyqrcode

	out = io.BytesIO()
	pyqrcode.create(text, error="M").png(out, scale=6, quiet_zone=2)
	return f"data:image/png;base64,{base64.b64encode(out.getvalue()).decode()}"
