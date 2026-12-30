# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Item photos, and what a business puts on its bills.

Pinned: a picture is stored small, private and without what the phone hid in it; what is
not a picture is refused; bank and UPI details are checked; a UPI code asks for exactly
what is owed and goes once the bill is paid.
"""

import base64
import io

import frappe
from PIL import Image

from netgainz.net_gainz.operations import bills, business, goods, photos, purchases
from netgainz.net_gainz.operations.test_orders import STAFF_USER, OrderCase

BANK = {
	"account_name": "Test Shop",
	"account_number": "0000 1111 2222",
	"ifsc": "test0000001",
	"bank_name": "Test Bank",
}


def picture(size=(1600, 1200), kind="JPEG", **kw) -> str:
	out = io.BytesIO()
	Image.new("RGB", size, "teal").save(out, kind, **kw)
	return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


class TestPictures(OrderCase):
	def _photo(self):
		return frappe.db.get_value("Goods Item", self.backdrop, "photo")

	def test_a_photo_is_small_private_and_says_nothing_else(self):
		hidden = Image.Exif()
		hidden[0x010F] = "SecretPhone"
		goods.set_photo(self.backdrop, picture(exif=hidden.tobytes()))
		url = self._photo()
		self.assertTrue(url.startswith("/private/files/"))
		content = photos.read(url)
		self.assertEqual(max(Image.open(io.BytesIO(content)).size), 720)
		self.assertNotIn(b"SecretPhone", content)
		row = next(g for g in goods.list_goods()["goods"] if g["name"] == self.backdrop)
		self.assertEqual(row["photo"], url)

	def test_a_new_photo_replaces_the_old_and_can_be_taken_off(self):
		goods.set_photo(self.backdrop, picture())
		old = self._photo()
		goods.set_photo(self.backdrop, picture((300, 300)))
		self.assertNotEqual(self._photo(), old)
		self.assertFalse(frappe.db.exists("File", {"file_url": old}))
		goods.set_photo(self.backdrop)
		self.assertIsNone(self._photo())
		self.assertRaises(frappe.DoesNotExistError, goods.photo, self.backdrop)

	def test_what_is_not_a_picture_is_refused(self):
		page = "data:image/png;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode()
		for bad in ("data:image/png;base64,@@@", page):
			with self.assertRaises(frappe.ValidationError):
				goods.set_photo(self.backdrop, bad)
		self.assertFalse(self._photo())

	def test_staff_see_photos_and_only_the_owner_changes_them(self):
		goods.set_photo(self.backdrop, picture())
		frappe.set_user(STAFF_USER)
		goods.photo(self.backdrop)
		self.assertEqual(frappe.local.response.content_type, "image/jpeg")
		self.assertRaises(frappe.PermissionError, goods.set_photo, self.backdrop, picture())
		self.assertRaises(frappe.PermissionError, business.details)
		self.assertRaises(frappe.PermissionError, business.save_details)

	def test_a_photo_comes_in_with_the_suppliers_bill(self):
		new = f"PICT Lantern {self.tag}"
		hsn = frappe.db.get_value("Goods Item", self.backdrop, "gst_hsn_code")
		bill = purchases.add_bill(
			self.supplier,
			[{"goods_item": new, "qty": 2, "unit_cost": 100, "sell_price": 200, "photo": picture()}],
			frappe.generate_hash(length=8),
			new_items={"gst_rate": 18, "gst_hsn_code": hsn, "unit": "Nos"},
		)["bill"]
		self.assertTrue(frappe.db.get_value("Goods Item", {"goods_name": new}, "photo"))
		self.assertTrue(purchases.get_bill(bill)["items"][0]["photo"])

	# ---- on the bill ------------------------------------------------------ #
	def test_bank_and_upi_details_are_checked(self):
		for words, bad in (
			("UPI ID", {"upi_id": "nobank"}),
			("UPI ID", {"upi_id": "a b&am=1@bank"}),
			("all four", {"ifsc": "TEST0000001"}),
			("IFSC", {**BANK, "ifsc": "TEST1000001"}),
			("account number", {**BANK, "account_number": "12ab34567"}),
			("email", {"email": "nowhere"}),
		):
			self._refused(words, business.save_details, **bad)
		saved = business.save_details(upi_id="shop@test", note="Come again", **BANK)
		self.assertEqual((saved["account_number"], saved["ifsc"]), ("000011112222", "TEST0000001"))

	def test_the_bill_shows_them_and_the_code_asks_for_what_is_owed(self):
		business.save_details(upi_id="shop@test", note="Come <b>again</b>", logo=picture(kind="PNG"), **BANK)
		self._bill()
		sale = bills.create_bill(
			f"PICT Buyer {self.tag}", [{"goods_item": self.backdrop, "qty": 1, "rate": 3000}], 1000, "Cash"
		)
		paper = bills._bill(sale["name"])
		self.assertTrue(paper["logo"].startswith("data:image/png"))
		self.assertEqual(paper["upi"]["id"], "shop@test")
		page = bills.bill_html(sale["name"])
		for words in ("000011112222", "TEST0000001", "shop@test", "Come &lt;b&gt;again"):
			self.assertIn(words, page)
		link = business.upi_link("shop@test", "A & B", sale["bill_no"], sale["balance"])
		self.assertIn("pa=shop@test&pn=A%20%26%20B&am=2540.00&cu=INR", link)
		bills.collect(sale["name"], 2540)
		self.assertIsNone(bills._bill(sale["name"])["upi"])
		self.assertIsNone(business.save_details(remove_logo=1)["logo"])

	def test_an_empty_business_prints_a_plain_bill(self):
		business.save_details(remove_logo=1)
		self._bill()
		sale = bills.create_bill(
			f"PICT Buyer {self.tag}", [{"goods_item": self.backdrop, "qty": 1, "rate": 3000}], 0, "Cash"
		)
		page = bills.bill_html(sale["name"])
		self.assertNotIn("<img", page)
		self.assertNotIn("Bank transfer", page)
		self.assertIn("Thank you for your business.", page)
