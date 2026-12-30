# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Pictures the owner takes: an item for sale, the logo on a bill.

Every picture is read and written again here, never stored as it came. That keeps it
small, turns it the right way up, and drops what a phone hides in it, such as the place
it was taken. The files are private; a screen gets them through a signed-in request.
"""

import base64
import binascii
import io

import frappe

LIMIT = 8 * 1024 * 1024
KINDS = ("JPEG", "PNG", "WEBP")


def save(doctype, name, field, data, side, see_through=False) -> str:
	"""Store ``data`` (a data: address) as the picture of one record; returns its address."""
	from PIL import Image, ImageOps, UnidentifiedImageError

	try:
		raw = base64.b64decode((data or "").split(",", 1)[-1], validate=True)
	except (binascii.Error, ValueError):
		raw = b""
	if not raw:
		frappe.throw("That picture could not be read. Try another one.")
	if len(raw) > LIMIT:
		frappe.throw("That picture is too large. Choose one under 8 MB.")
	try:
		picture = Image.open(io.BytesIO(raw), formats=KINDS)
		if picture.width * picture.height > 50_000_000:
			frappe.throw("That picture is too large. Choose a smaller one.")
		picture = ImageOps.exif_transpose(picture)
		picture.thumbnail((side, side))
		out = io.BytesIO()
		if see_through:
			picture.convert("RGBA").save(out, "PNG", optimize=True)
		else:
			clear = picture.convert("RGBA")
			paper = Image.new("RGB", clear.size, "white")
			paper.paste(clear, mask=clear.getchannel("A"))
			paper.save(out, "JPEG", quality=82, optimize=True)
	except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
		frappe.throw("That file is not a picture we can use. Choose a photo (JPG or PNG).")

	clear_old(doctype, name, field)
	return (
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{frappe.generate_hash(length=12)}.{'png' if see_through else 'jpg'}",
				"attached_to_doctype": doctype,
				"attached_to_name": name,
				"attached_to_field": field,
				"is_private": 1,
				"content": out.getvalue(),
			}
		)
		.insert(ignore_permissions=True)
		.file_url
	)


def clear_old(doctype, name, field) -> None:
	for old in frappe.get_all(
		"File",
		filters={"attached_to_doctype": doctype, "attached_to_name": name, "attached_to_field": field},
		pluck="name",
	):
		frappe.delete_doc("File", old, ignore_permissions=True, force=True)


def read(url) -> bytes | None:
	"""The picture itself, or nothing when its file has gone."""
	found = url and frappe.db.get_value("File", {"file_url": url})
	if not found:
		return None
	try:
		return frappe.get_doc("File", found).get_content()
	except OSError:
		return None
