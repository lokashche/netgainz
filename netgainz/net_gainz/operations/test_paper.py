# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""The pages of an invoice: how many items fit, and that the PDF has the pages the preview shows."""

import io

import frappe
from frappe.tests.utils import FrappeTestCase

from netgainz.net_gainz.operations import bills, paper, payments

LONG = " with powder coated finish, detachable base and carrying case for outdoor stage use"
PIXEL = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def _bill(items, codes=1, name="Iron lantern set of 3", **more) -> frappe._dict:
	"""An invoice with everything on it: logo, discount, a payment, bank account and UPI code."""
	hsn = ["7326", "67029090", "940540", "441990"][:codes]
	rates = {"CGST": 2.5, "SGST": 2.5}
	return frappe._dict(
		{
			"title": "Tax Invoice",
			"logo": PIXEL,
			"contact": "9000000000 · shop@example.com",
			"bank": {
				"name": "Example Events",
				"number": "000000000000",
				"ifsc": "ABCD0000000",
				"bank": "Example",
			},
			"upi": {"id": "shop@bank", "code": PIXEL},
			"note": "Thank you for your business.",
			"number": "INV/26-27/0001",
			"date": "2 Jan 2027",
			"seller": {
				"name": "Example Event Props",
				"lines": ["12 First Floor, Example Street, Anna Nagar West", "Chennai 600040, Tamil Nadu"],
				"gstin": "33AAAAA0000A1Z9",
			},
			"buyer": {
				"name": "Sample Weddings and Events",
				"lines": ["4/210 Example Main Road, Near Example Bus Stand", "Madurai 625001, Tamil Nadu"],
				"gstin": "33BBBBB0000B1Z0",
				"phone": "9000000001",
			},
			"deliver": [
				"Example Mahal, Hall 2, 45 Example Bypass Road, Near Example Flyover",
				"Madurai\u00a0625016, Tamil\u00a0Nadu\u00a0(33)",
			],
			"place_of_supply": "Tamil\u00a0Nadu\u00a0(33)",
			"reverse_charge": "No",
			"order_no": "ORD-2026-0009",
			"registered": True,
			"lines": [
				{
					"name": f"KV-{i} {name}",
					"hsn": hsn[i % codes],
					"qty": "12",
					"unit": "Nos",
					"rate": 12500.0,
					"gst": 5.0,
					"total": 150000.0,
				}
				for i in range(items)
			],
			"subtotal": 150000.0 * items,
			"discount": 1000.0,
			"taxable": 150000.0 * items - 1000,
			"taxes": [{"label": t, "amount": 3725.0, "rate": r} for t, r in rates.items()],
			"tax_table": [
				{"hsn": h, "rates": rates, "taxable": 1000.0, "tax": dict.fromkeys(rates, 25.0)} for h in hsn
			],
			"total": 156450.0 * items,
			"words": "Rupees One Lakh Fifteen Thousand Nine Hundred Seventy Five and Twelve Paise Only",
			"payments": [
				{"date": "20 Dec 2026", "mode": "UPI", "reference": "000000000000", "amount": 5000.0}
			],
			"notes": [],
			"refunded": 0.0,
			"credited": 0.0,
			"paid": 5000.0,
			"balance": 156450.0 * items - 5000,
			**more,
		}
	)


def _items(b) -> list[int]:
	return [len(s["lines"]) for s in paper.sheets(b)]


class TestPaper(FrappeTestCase):
	def _pages(self, b) -> list[str]:
		from pypdf import PdfReader

		bills.send_pdf(b.number, paper.draw(b))
		pdf = frappe.local.response.filecontent
		return [page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages]

	def test_twenty_items_fit_on_one_page_with_everything_on_it(self):
		for b in (
			_bill(1),
			_bill(15),
			_bill(20),
			_bill(20, codes=4),
			_bill(20, name="Iron lantern set of 3, antique finish"),
		):
			with self.subTest(items=len(b.lines), codes=len(b.tax_table)):
				self.assertEqual(_items(b), [len(b.lines)])
				pages = self._pages(b)
				self.assertEqual(len(pages), 1)
				for words in ("Authorised signatory", "Deliver to", "Goods received by", "already included"):
					self.assertIn(words, pages[0])
				self.assertNotIn("Page 1", pages[0])

	def test_a_second_page_repeats_who_and_what_it_is(self):
		b = _bill(45, codes=4)
		first, last = self._pages(b)
		for page in (first, last):
			for words in (
				"Example Event Props",
				b.number,
				"Sample Weddings and Events",
				"Original for recipient",
				"HSN/SAC",
				"Amount",
			):
				self.assertIn(words, page)
		on = len(paper.sheets(b)[0]["lines"])
		self.assertIn(f"Items 1 to {on} of 45, continued on page 2", first)
		self.assertIn(f"Items {on + 1} to 45 of 45", last)
		self.assertIn("Page 2 of 2", last)
		self.assertNotIn("Balance due", first)
		self.assertIn("Balance due", last)
		numbers = [line["no"] for s in paper.sheets(b) for line in s["lines"]]
		self.assertEqual(numbers, list(range(1, 46)))

	def test_the_pdf_has_the_pages_the_preview_shows(self):
		for b in (
			*(_bill(n) for n in (23, 24, 25, 39, 40, 41, 60, 90)),
			_bill(30, codes=4, name="Iron lantern" + LONG),
			_bill(
				25, estimate=True, title="Estimate", notes=None, payments=None, tax_table=None, balance=0.0
			),
			_bill(30, name="A" * 120),
			_bill(30, name="குத்துவிளக்கு பெரியது"),
		):
			with self.subTest(items=len(b.lines), name=b.lines[0]["name"]):
				self.assertEqual(len(self._pages(b)), len(paper.sheets(b)))
				self.assertEqual(sum(_items(b)), len(b.lines))

	def test_totals_are_never_alone(self):
		for n in range(1, 95):
			sheets = paper.sheets(_bill(n))
			self.assertTrue(sheets[-1]["lines"], n)
			self.assertEqual(sheets[-1]["parts"], ["sum", "tax", "end"], n)

	def test_what_is_bought_is_counted(self):
		"""In pieces only when everything is counted in the same unit."""
		lines = _bill(3).lines
		self.assertEqual(paper._count(lines), "3 items, 36 Nos")
		self.assertEqual(paper._count(lines[:1]), "1 item, 12 Nos")
		lines[0]["unit"] = "Set"
		self.assertEqual(paper._count(lines), "3 items")

	def test_the_totals_add_up_after_something_came_back(self):
		"""Paid 5,000 of 10,000, then returned 2,000: 500 in cash, 300 kept, the rest off the bill."""
		note = [frappe._dict(name="CN/26-27/0001", amount=2000.0)]
		b = _bill(3, total=10000.0, notes=note, refunded=500.0, credited=300.0, paid=4200.0, balance=3800.0)
		self.assertEqual(paper._received(b), 5000)
		self.assertEqual(b.total - 2000 - paper._received(b) + b.refunded + b.credited, b.balance)
		self.assertIn("-5,000.00", paper.draw(b))
		self.assertEqual(len(self._pages(b)), 1)

		# Nothing came back: the payments are shown only beside a balance.
		self.assertEqual(paper._received(_bill(3)), 5000)
		self.assertEqual(paper._received(_bill(3, balance=0.0)), 0)

	def test_a_long_number_stays_on_one_line(self):
		"""The longest GST allows is 16 characters."""
		for number in ("INV/2026-27/0001", "SINV/26-27/00001", "CN/2026-27/00888"):
			self.assertEqual(paper._rows(number, paper.ABOUT, 11.5, True), 1, number)

	def test_the_shops_note_is_on_invoices_only(self):
		note = "Goods once sold will be exchanged within 7 days."
		for more, shown in (
			({}, True),
			({"estimate": True}, False),
			({"against": {"number": "INV/26-27/0001", "date": "2 Jan 2027"}}, False),
		):
			b = _bill(3, note=note, given_back=0.0, held=0.0, **more)
			self.assertEqual(note in paper.draw(b), shown, more)
			self.assertEqual("Goods received by" in paper.draw(b), shown, more)

	def test_amounts_are_written_as_on_a_cheque(self):
		for amount, words in (
			(115975.12, "Rupees One Lakh Fifteen Thousand Nine Hundred Seventy Five and Twelve Paise Only"),
			(500, "Rupees Five Hundred Only"),
			(100001.01, "Rupees One Lakh One and One Paisa Only"),
			(0.5, "Fifty Paise Only"),
		):
			self.assertEqual(payments.in_words(amount), words)

	def test_a_very_long_tax_table_goes_over_pages_whole(self):
		b = _bill(2)
		b.tax_table = b.tax_table * 42
		parts = [s["parts"] for s in paper.sheets(b)]
		self.assertEqual([p for page in parts for p in page], ["sum", "tax", "end"])
		self.assertEqual(len(self._pages(b)), len(parts))
