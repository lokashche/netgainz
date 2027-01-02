# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""How an invoice, credit note or estimate is laid out on A4 pages.

The pages are decided here and drawn by ``templates/bill.html``, so the preview, the PDF
and the printer all show the same ones. Text is measured in the font the page carries
with it. The sizes below are the ones in that template's styles: change them together.
"""

import base64
import re
from functools import lru_cache
from math import ceil

import frappe
from frappe.utils import flt, formatdate
from PIL import ImageFont

from netgainz.net_gainz.operations import payments

WIDTH = 722  # between the side margins
ROOM = 1054  # between the top and bottom margins, and a little to spare
LINE, SMALL = 15, 13
AGAIN = 52  # the short heading of a later page
HEAD = 24  # the column headings of the items
LOGO = (164, 72)  # its column, and its greatest height
TITLE = 150
# The columns beside the item's name.
NUMBER, HSN, QTY, RATE, GST, AMOUNT = 30, 72, 78, 88, 60, 100
# Who it is for, its number, the place of supply, and where the goods go.
BUYER, ABOUT, ORDER, PLACE, DELIVER = 296, 121, 101, 94, 418
WORDS = 326  # the amount in words and the payments, beside the totals
RECEIVED = 69  # the place for the customer to sign for the goods
NOTE = 506  # the note, beside the place to sign
QR, UPI, BANK = 88, 172, 226
STAMP = 79  # 21 mm for the shop's stamp and signature
# Totals are never alone on a page: this many items go with them.
KEEP = 2


def day(date) -> str:
	"""A date as it is printed. It is not broken over two lines."""
	return formatdate(date, "d MMM yyyy").replace(" ", "\u00a0")


def _path(bold) -> str:
	return f"{frappe.get_app_path('netgainz')}/templates/fonts/Inter-{'SemiBold' if bold else 'Regular'}.ttf"


@lru_cache(maxsize=2)
def _font(bold):
	return ImageFont.truetype(_path(bold), 100, layout_engine=ImageFont.Layout.BASIC)


@lru_cache(maxsize=2)
def _embedded(bold) -> str:
	with open(_path(bold), "rb") as f:
		return base64.b64encode(f.read()).decode()


def _wide(text, size, bold) -> float:
	# A letter the font does not have is drawn in another, so it is taken as a full square.
	known = "".join(
		c
		for c in text
		if ord(c) < 0x180 or c in "\u2013\u2014\u2018\u2019\u201c\u201d\u2022\u2026\u20b9\u2212"
	)
	# A little over: the PDF maker sets letters up to 5% wider than a browser.
	return (_font(bold).getlength(known) / 100 + len(text) - len(known)) * size * 1.06


def _rows(text, width, size=11.5, bold=False) -> int:
	"""How many lines ``text`` takes in ``width``; none if there is no text."""
	rows, used, space = 0, 0.0, _wide(" ", size, bold)
	# Not at a space that holds two words together.
	for word in re.split(r"[ \t\r\n]+", str(text or "").strip()):
		if not word:
			continue
		w = _wide(word, size, bold)
		if rows and used + space + w <= width:
			used += space + w
			continue
		rows += max(1, ceil(w / width))
		used = w % width
	return rows


def _joined(*texts) -> str:
	return " · ".join(t for t in texts if t)


def _known_by(party) -> str:
	"""The GSTIN and phone of whoever it is for."""
	return _joined(
		party.get("gstin") and f"GSTIN\u00a0{party['gstin']}",
		party.get("phone") and "Phone\u00a0" + party["phone"].replace(" ", "\u00a0"),
	)


def _payment(p) -> str:
	how = f"{p['mode']} ref. no. {p['reference']}" if p.get("reference") else p["mode"]
	return _joined(p["date"], how)


def _count(lines) -> str:
	"""How many items, and how many pieces when all are counted in the same unit."""
	items = f"{len(lines)} item{'' if len(lines) == 1 else 's'}"
	units = {line["unit"] for line in lines}
	if len(units) != 1:
		return items
	return f"{items}, {flt(sum(flt(line['qty']) for line in lines), 3):.10g} {units.pop()}"


def _signs_for(b) -> bool:
	"""Whether the customer signs for the goods: on an invoice, unless it is cancelled."""
	return not (b.estimate or b.against or b.cancelled)


def _note(b) -> str:
	"""The shop's own note is about a sale: not for a price only, or goods given back."""
	if b.estimate:
		return "This is an estimate, not a tax invoice."
	return "" if b.against else b.note


def _top(b) -> int:
	"""The heading of the first page: the business, then the customer and the details."""
	width = WIDTH - TITLE - (LOGO[0] if b.logo else 0)
	seller = 22 * _rows(b.seller["name"], width, 18, True)
	gstin = b.seller.get("gstin") and f"GSTIN {b.seller['gstin']}"
	seller += LINE * sum(_rows(t, width) for t in (", ".join(b.seller["lines"]), b.contact, gstin))
	# The title, with the two lines a GST invoice has under it.
	seller = max(seller, 22 + 2 * LINE, LOGO[1] if b.logo else 0)
	buyer = SMALL + 18 * _rows(b.buyer["name"], BUYER, 13, True)
	buyer += LINE * _rows(", ".join(b.buyer["lines"]), BUYER)
	buyer += LINE * _rows(_known_by(b.buyer), BUYER)
	about = SMALL + LINE * _rows(b.number, ABOUT, 11.5, True)
	about += LINE * _rows(b.revision and f"Revision {b.revision}, {b.revised_on}", ABOUT)
	about += LINE * _rows(b.earlier_number and f"Earlier number {b.earlier_number}", ABOUT)
	about += LINE * _rows(b.replaces and f"Replaces {b.replaces}", ABOUT)
	other = _rows(b.against["number"], ORDER) + 1 if b.against else _rows(b.order_no, ORDER)
	about = max(about, SMALL + LINE * max(other, _rows(b.place_of_supply, PLACE)))
	if b.deliver:
		about += 4 + SMALL + LINE * _rows(", ".join(b.deliver), DELIVER)
	return seller + 6 + max(buyer, about) + 16 + 8


def _item(line, registered) -> int:
	width = WIDTH - NUMBER - QTY - RATE - AMOUNT - (HSN + GST if registered else 0) - 8
	return LINE * max(1, _rows(line["name"], width)) + 5


def _received(b) -> float:
	"""All the customer's payments, as a line of the totals. What is given back is a line too,
	so "paid" is what remains. None of it is shown when "Paid in full" says the same."""
	if b.estimate or b.against or b.cancelled:
		return 0.0
	back = b.refunded + b.credited
	return b.paid + back if b.balance > 0.005 or back > 0.005 else 0.0


def _sum(b) -> int:
	"""The amount in words, payments and the customer's signature on one side, the totals
	on the other."""
	left = SMALL + LINE * _rows(b.words, WORDS)
	if b.payments:
		left += 8 + SMALL + sum(LINE * _rows(_payment(p), WORDS - 74) + 2 for p in b.payments)
	if _signs_for(b):
		left += RECEIVED
	rows = 1 + bool(b.discount) + bool(b.registered) + len(b.taxes)
	status = 0
	if b.against:
		status = sum(x > 0.005 for x in (b.total - b.given_back - b.held, b.given_back, b.held))
	elif b.cancelled:
		status = 1 + len(b.notes)
	elif not b.estimate:
		rows += len(b.notes) + sum(x > 0.005 for x in (b.refunded, b.credited))
		rows += _received(b) > 0.005
		status = 1
	return 8 + max(left, 17 * rows + 30 + 24 * status)


def _tax(b) -> int:
	rows = len(b.tax_table or [])
	# One row is its own total.
	return 6 + 14 + 20 + 18 * (rows + (rows > 1)) if b.registered and rows else 0


def pays(b) -> bool:
	"""Whether it asks for money, and so says where to send it."""
	owed = not (b.estimate or b.against or b.cancelled) and b.balance > 0.005
	return bool(owed and (b.bank or b.upi))


def _pay(b) -> int:
	"""The UPI code, and beside it the UPI ID and the bank account."""
	rows = []
	if b.upi:
		rows.append(1 + _rows(f"UPI ID {b.upi['id']}", UPI - 20))
	if b.bank:
		facts = {"Account name": "name", "Account no.": "number", "IFSC": "ifsc", "Bank": "bank"}
		rows.append(sum(_rows(f"{k} {b.bank[v]}", BANK, 11.5, True) for k, v in facts.items() if b.bank[v]))
	return max(QR, *(SMALL + LINE * n for n in rows)) + 6


def _end(b) -> int:
	"""Where to pay, the note, and the place to sign."""
	sign = LINE * (_rows(f"For {b.seller['name']}", WIDTH - NOTE - 16) + 1) + STAMP
	return 8 + max((_pay(b) if pays(b) else 0) + LINE * _rows(_note(b), NOTE), sign)


def sheets(b) -> list[dict]:
	"""The pages: the items on each, and which of the closing parts come after them."""
	parts = [
		(part, height) for part, height in (("sum", _sum(b)), ("tax", _tax(b)), ("end", _end(b))) if height
	]
	closing = sum(height for _part, height in parts)
	full = ROOM - AGAIN - HEAD
	pages, left = [[]], ROOM - _top(b) - HEAD
	heights = [_item(line, b.registered) for line in b.lines]
	for no, (line, height) in enumerate(zip(b.lines, heights, strict=True), 1):
		if height > left and pages[-1]:
			pages.append([])
			left = full
		pages[-1].append({**line, "no": no})
		left -= height
	if closing > left:
		with_them = closing + sum(heights[-KEEP:])
		if len(pages[-1]) > KEEP and with_them <= full:
			pages[-1], last = pages[-1][:-KEEP], pages[-1][-KEEP:]
			pages.append(last)
			left = full - sum(heights[-KEEP:])
	out = [{"lines": lines, "parts": []} for lines in pages]
	for part, height in parts:
		if height > left and (out[-1]["lines"] or out[-1]["parts"]):
			out.append({"lines": [], "parts": []})
			left = ROOM - AGAIN
		out[-1]["parts"].append(part)
		left -= height
	return out


def draw(b) -> str:
	"""The pages as HTML, for showing, printing and the PDF."""
	b = frappe._dict(b)
	return frappe.render_template(
		"netgainz/templates/bill.html",
		{
			"b": b,
			"sheets": sheets(b),
			"pays": pays(b),
			"count": _count(b.lines),
			"known_by": _known_by(b.buyer),
			"payment": _payment,
			"received": _received(b),
			"signs_for": _signs_for(b),
			"note": _note(b),
			"money": payments.money,
			"fonts": {"normal": _embedded(False), "bold": _embedded(True)},
		},
	)
