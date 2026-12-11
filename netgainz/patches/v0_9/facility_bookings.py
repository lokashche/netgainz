# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Turf T-1: bring an existing site up to facility bookings, booking apps, the shop
and the equipment register.

post_model_sync — the new doctypes are already synced. Two things a migrate does not
do by itself:

1. **Permissions.** On a site where the matrix has been applied, a doctype's JSON
   role rows are not enough to rely on: the matrix is what every other NetGainz
   doctype is permissioned by, and it also writes the explicit System Manager row
   (see ``permissions.apply_permission_matrix`` for why that one matters). Re-apply
   it so Gym Owner / Gym Staff reach the new doctypes exactly as designed.
2. **Settings added to a Single that already has saved values.** A field added
   later reads as empty there, not as its default. Seed the ones whose default is
   not "off / blank": the facility wording ("Turf" / "Turfs"), booking prices that
   already include GST, and the daily equipment reminder. A business that has
   chosen its own is left alone.

Listed more than once in patches.txt (the house way of re-running the matrix as
doctypes are added), so it must stay idempotent: the matrix only rewrites rows whose
flags differ, and a setting is seeded only while nothing is stored for it. Slot
bookings and the shop both stay switched off until the owner turns them on.
"""

import frappe

SEEDS = {
	"facility_term_singular": "Turf",
	"facility_term_plural": "Turfs",
	"booking_prices_include_tax": 1,
	"equipment_reminders_enabled": 1,
}


def execute():
	if frappe.db.table_exists("Custom DocPerm"):
		from netgainz.net_gainz import permissions

		permissions.apply_permission_matrix()

	if not frappe.db.exists("DocType", "Business Settings"):
		return
	meta = frappe.get_meta("Business Settings")
	stored = frappe.db.get_singles_dict("Business Settings")
	for field, value in SEEDS.items():
		if meta.has_field(field) and stored.get(field) in (None, ""):
			frappe.db.set_single_value("Business Settings", field, value)
