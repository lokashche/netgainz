# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from netgainz.net_gainz import permissions
from netgainz.net_gainz.accounting import branch as branch_mod
from netgainz.net_gainz.operations import renewals


def _member(name):
	return frappe.get_doc({"doctype": "Member", "full_name": name}).insert(ignore_permissions=True)


def _sub(member, next_renewal):
	return frappe.get_doc({"doctype": "Membership", "member": member, "next_renewal": next_renewal}).insert(
		ignore_permissions=True
	)


class TestRenewals(FrappeTestCase):
	def setUp(self):
		self.docs = []
		self.m_due = _member("Renewal Due Member")
		self.m_overdue = _member("Renewal Overdue Member")
		self.m_renewed = _member("Renewal Renewed Member")
		self.docs += [self.m_due, self.m_overdue, self.m_renewed]

		self.s_due = _sub(self.m_due.name, add_days(today(), 3))
		self.s_overdue = _sub(self.m_overdue.name, add_days(today(), -10))
		# A member who lapsed once but has since renewed: the OLD sub is overdue,
		# the NEW one is due soon — only the latest should count.
		self.s_old = _sub(self.m_renewed.name, add_days(today(), -5))
		self.s_new = _sub(self.m_renewed.name, add_days(today(), 4))
		self.docs += [self.s_due, self.s_overdue, self.s_old, self.s_new]

	def tearDown(self):
		for doc in reversed(self.docs):
			frappe.delete_doc(doc.doctype, doc.name, ignore_permissions=True, force=True)

	def test_due_soon_within_window(self):
		data = renewals.get_renewals(within_days=7)
		due_names = {r["subscription"] for r in data["due_soon"]}
		self.assertIn(self.s_due.name, due_names)

	def test_overdue_listed(self):
		data = renewals.get_renewals(within_days=7)
		overdue_names = {r["subscription"] for r in data["overdue"]}
		self.assertIn(self.s_overdue.name, overdue_names)

	def test_only_latest_membership_counts(self):
		data = renewals.get_renewals(within_days=7)
		due_names = {r["subscription"] for r in data["due_soon"]}
		overdue_names = {r["subscription"] for r in data["overdue"]}
		# The renewed member appears via the NEW sub (due soon), never the old one.
		self.assertIn(self.s_new.name, due_names)
		self.assertNotIn(self.s_old.name, overdue_names)
		self.assertNotIn(self.s_old.name, due_names)

	def test_reminder_disabled_returns_none(self):
		frappe.db.set_single_value("Business Settings", "renewal_reminders_enabled", 0)
		self.assertIsNone(renewals.notify_due_renewals())


def _login(email, *roles):
	"""A login holding exactly these roles. Rolled back with the test."""
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles(*roles)
	return email


class TestReminderRecipients(FrappeTestCase):
	"""Who the daily reminders are addressed to — every digest shares this list."""

	def test_an_owner_without_system_manager_is_reminded(self):
		# The login the Staff screen makes for an owner: Gym Owner and nothing else.
		owner = _login("reminders-owner@example.com", permissions.GYM_OWNER)
		self.assertIn(owner, renewals._owner_users())

	def test_a_system_manager_is_still_reminded(self):
		admin = _login("reminders-admin@example.com", permissions.SYSTEM_MANAGER)
		self.assertIn(admin, renewals._owner_users())

	def test_a_login_limited_to_a_branch_is_left_out(self):
		# The digests cover the whole business; a branch manager must not be sent
		# other branches' members and money.
		manager = _login("reminders-branch@example.com", permissions.GYM_OWNER)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": manager,
				"allow": "Business Branch",
				"for_value": branch_mod.ensure_default_branch(),
			}
		).insert(ignore_permissions=True)
		self.assertNotIn(manager, renewals._owner_users())

	def test_front_desk_staff_are_not_reminded(self):
		staff = _login("reminders-staff@example.com", permissions.GYM_STAFF)
		self.assertNotIn(staff, renewals._owner_users())

	def test_a_disabled_login_is_not_reminded(self):
		gone = _login("reminders-gone@example.com", permissions.GYM_OWNER)
		frappe.db.set_value("User", gone, "enabled", 0)
		self.assertNotIn(gone, renewals._owner_users())

	def test_nobody_is_listed_twice(self):
		both = _login("reminders-both@example.com", permissions.GYM_OWNER, permissions.SYSTEM_MANAGER)
		self.assertEqual(renewals._owner_users().count(both), 1)
