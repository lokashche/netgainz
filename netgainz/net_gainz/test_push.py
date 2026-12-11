# Copyright (c) 2026, Quantslate Solutions and Contributors
# See license.txt
"""Web push: what must stay true for a reminder to reach a phone.

* the site's key pair is made once and never changes — a new one would cut off
  every device without an error anywhere;
* the server only ever calls a real push service, with an empty body, signed so
  that service can tell it is this site;
* a browser that dropped its subscription is forgotten at once, one that keeps
  failing after five tries, and neither stops the other devices;
* the phone is handed its own user's reminders only, as plain text, each with the
  screen it opens;
* every method is for gym logins, and acts for whoever is signed in.

Nothing here touches the network (``requests.post`` is mocked throughout) and
nothing may be saved for good: these tests run on sites people are using, and
``send_test`` commits. So ``commit`` is mocked too, for every test.
"""

import base64
import inspect
import re
import time
from unittest.mock import Mock, patch

import frappe
import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import ec
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from netgainz.net_gainz import permissions, push
from netgainz.net_gainz.accounting import collections

OWNER = "push-owner@example.com"
DESK = "push-desk@example.com"
LOGINS = ((OWNER, permissions.GYM_OWNER), (DESK, permissions.GYM_STAFF))

FCM = "https://fcm.googleapis.com/fcm/send/push-test-"
PUSH_JOB = "netgainz.net_gainz.push.send_to_user"


def _answer(status):
	return Mock(status_code=status, text="")


def _unb64url(text) -> bytes:
	return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _run_now(method, queue="default", enqueue_after_commit=False, **kwargs):
	"""Stand in for the background worker: run the queued job on the spot."""
	return frappe.call(method, **kwargs)


def _push_jobs(enqueue) -> list:
	return [call for call in enqueue.call_args_list if call.args and call.args[0] == PUSH_JOB]


class TestPush(FrappeTestCase):
	def setUp(self):
		# First, before anything is written: nothing in a test is ever saved for good.
		commit = patch.object(frappe.local.db, "commit")
		self.commit = commit.start()
		self.addCleanup(commit.stop)
		post = patch("requests.post", return_value=_answer(201))
		self.post = post.start()
		self.addCleanup(post.stop)

		permissions.ensure_roles()
		self.addCleanup(frappe.set_user, "Administrator")
		for email, role in LOGINS:
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": email,
						"first_name": email.split("@")[0],
						"send_welcome_email": 0,
						"roles": [{"role": role}],
					}
				).insert(ignore_permissions=True)
		logins = [email for email, _ in LOGINS]
		frappe.db.delete("Push Subscription", {"user": ["in", logins]})
		frappe.db.delete("Notification Log", {"for_user": ["in", logins]})

		# The hook stays silent in every other module's tests; here it is under test.
		frappe.flags.push_in_test = True
		self.addCleanup(frappe.flags.pop, "push_in_test", None)

	# ---- helpers ------------------------------------------------------------ #
	def _subscribe(self, user, tag="phone") -> str:
		frappe.set_user(user)
		endpoint = FCM + tag
		push.save_subscription(endpoint, p256dh="p256dh-key", auth="auth-secret", device=f"Chrome ({tag})")
		frappe.set_user("Administrator")
		return endpoint

	def _remind(self, user, subject="3 membership(s) due for renewal within 7 days", **fields):
		"""Raise a reminder the way the daily digests do."""
		return frappe.get_doc(
			{"doctype": "Notification Log", "for_user": user, "type": "Alert", "subject": subject, **fields}
		).insert(ignore_permissions=True)

	def _device(self, user):
		return frappe.db.get_value(
			"Push Subscription", {"user": user}, ["name", "failures", "last_sent_on"], as_dict=True
		)

	def _forget_key(self):
		"""Be a site that has never sent a push. Undone the moment the test ends, so
		the key this site really uses is back whatever a later test does."""
		frappe.db.savepoint("push_key")
		self.addCleanup(frappe.db.rollback, save_point="push_key")
		frappe.db.delete("__Auth", dict(zip(("doctype", "name", "fieldname"), push.KEY_HOLDER, strict=True)))

	# ---- the site's key pair ------------------------------------------------- #
	def test_the_key_pair_is_made_once_and_then_never_changes(self):
		self._forget_key()
		frappe.local.flags.commit = False
		self.addCleanup(frappe.local.flags.pop, "commit", None)
		frappe.set_user(OWNER)

		first = push.get_public_key()["public_key"]
		self.assertEqual(push.get_public_key(), {"public_key": first})

		point = _unb64url(first)
		self.assertEqual(len(point), 65)
		self.assertEqual(point[0], 0x04)
		self.assertNotIn("=", first)
		# It was made by a read, which Frappe rolls back unless told otherwise.
		self.assertTrue(frappe.local.flags.commit)

	def test_a_request_that_races_to_make_the_key_gets_the_one_already_made(self):
		self._forget_key()
		frappe.set_user(OWNER)
		first = push.get_public_key()["public_key"]
		winner = push._stored_secret()

		# A second request that looked before the key existed, and so makes its own:
		# the database lets only the first one in.
		self.assertEqual(push._create_secret(), winner)
		self.assertEqual(push._stored_secret(), winner)
		self.assertEqual(push.get_public_key()["public_key"], first)

	def test_saving_the_settings_leaves_the_key_alone(self):
		# Why the key is not a Password field on Business Settings: Frappe deletes
		# one that is saved blank. Nothing a settings save does may reach the key.
		frappe.set_user(OWNER)
		before = push.get_public_key()["public_key"]
		frappe.set_user("Administrator")
		frappe.get_single("Business Settings").save()
		frappe.set_user(OWNER)
		self.assertEqual(push.get_public_key()["public_key"], before)

	def test_the_private_key_is_not_readable_in_the_database(self):
		frappe.set_user(OWNER)
		push.get_public_key()
		stored = frappe.db.sql(
			"select `password` from `__Auth` where doctype = %s and name = %s and fieldname = %s",
			push.KEY_HOLDER,
		)[0][0]
		self.assertNotEqual(stored, push._stored_secret())
		self.assertEqual(len(_unb64url(push._stored_secret())), 32)

	# ---- the signed request -------------------------------------------------- #
	def _signed(self):
		"""(claims, public key) of the one push that was sent — verified, not just read."""
		header = self.post.call_args.kwargs["headers"]["Authorization"]
		token, public = re.fullmatch(r"vapid t=([\w.-]+), k=([\w-]+)", header).groups()
		key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64url(public))
		claims = jwt.decode(token, key, algorithms=["ES256"], audience="https://fcm.googleapis.com")
		return claims, public

	def test_a_push_is_signed_with_this_sites_key_for_that_push_service(self):
		self._subscribe(OWNER)
		with patch.dict(frappe.local.conf, {"push_contact": None}):
			push.send_to_user(OWNER)
		claims, public = self._signed()

		frappe.set_user(OWNER)
		self.assertEqual(public, push.get_public_key()["public_key"])
		self.assertEqual(claims["aud"], "https://fcm.googleapis.com")
		self.assertEqual(claims["sub"], f"https://{frappe.local.site}")
		self.assertTrue(0 < claims["exp"] - time.time() <= 24 * 60 * 60)

	def test_the_contact_comes_from_site_config_when_set(self):
		self._subscribe(OWNER)
		for configured, sent in (
			("mailto:owner@example.com", "mailto:owner@example.com"),
			("https://gym.example.com/contact", "https://gym.example.com/contact"),
			("owner@example.com", "mailto:owner@example.com"),
		):
			with self.subTest(push_contact=configured):
				with patch.dict(frappe.local.conf, {"push_contact": configured}):
					push.send_to_user(OWNER)
				self.assertEqual(self._signed()[0]["sub"], sent)

	# ---- remembering a browser ----------------------------------------------- #
	def test_an_address_that_is_not_a_push_service_is_refused(self):
		frappe.set_user(OWNER)
		for endpoint in (
			"http://fcm.googleapis.com/fcm/send/abc",  # not secure
			"https://example.com/push/abc",  # not a push service
			"https://127.0.0.1/admin",
			"https://localhost/fcm.googleapis.com",
			"https://fcm.googleapis.com.example.com/fcm/send/abc",
			"https://notpush.apple.com/abc",
			"https://example.com@fcm.googleapis.com/fcm/send/abc",
			"https://fcm.googleapis.com@example.com/fcm/send/abc",
			"https://fcm.googleapis.com:8443/fcm/send/abc",
			"https://fcm.googleapis.com\\@example.com/abc",
			"ftp://fcm.googleapis.com/fcm/send/abc",
			"",
		):
			with self.subTest(endpoint=endpoint), self.assertRaises(frappe.ValidationError):
				push.save_subscription(endpoint)
		self.assertEqual(push.my_devices(), {"devices": [], "count": 0})

	def test_each_browsers_push_service_is_accepted(self):
		frappe.set_user(OWNER)
		endpoints = (
			FCM + "chrome",
			"https://updates.push.services.mozilla.com/wpush/v2/push-test-firefox",
			"https://web.push.apple.com/push-test-safari",
			"https://wns2-par02p.notify.windows.com/w/?token=push-test-edge",
		)
		for count, endpoint in enumerate(endpoints, start=1):
			with self.subTest(endpoint=endpoint):
				self.assertEqual(push.save_subscription(endpoint), {"saved": True, "devices": count})

	def test_saving_the_same_browser_again_updates_it(self):
		frappe.set_user(OWNER)
		endpoint = FCM + "same"
		first = push.save_subscription(endpoint, "p256dh-key", "auth-secret", "Chrome on Android")
		again = push.save_subscription(endpoint, device="Chrome on Pixel")
		self.assertEqual(first, {"saved": True, "devices": 1})
		self.assertEqual(again, {"saved": True, "devices": 1})

		mine = push.my_devices()
		self.assertEqual(mine["count"], 1)
		(device,) = mine["devices"]
		self.assertEqual(set(device), {"name", "device", "creation", "last_sent_on"})
		self.assertEqual(device["device"], "Chrome on Pixel")
		self.assertIsNone(device["last_sent_on"])

	def test_a_browser_moves_to_whoever_signs_in_on_it(self):
		endpoint = self._subscribe(OWNER, "shared")
		push.send_to_user(OWNER)
		frappe.set_user(DESK)
		self.assertEqual(push.save_subscription(endpoint), {"saved": True, "devices": 1})
		# The pushes it carried for the last person are not this person's history.
		self.assertIsNone(push.my_devices()["devices"][0]["last_sent_on"])
		frappe.set_user(OWNER)
		self.assertEqual(push.my_devices()["count"], 0)
		self.assertEqual(frappe.db.count("Push Subscription", {"endpoint": endpoint}), 1)

	def test_two_tabs_saving_the_same_browser_at_once_is_not_an_error(self):
		endpoint = self._subscribe(OWNER, "tabs")
		looked, find = [], push._subscription_name

		def other_tabs_row_not_visible_yet(endpoint, latest=False):
			looked.append(latest)
			return find(endpoint, latest) if latest else None

		frappe.set_user(OWNER)
		with patch.object(push, "_subscription_name", side_effect=other_tabs_row_not_visible_yet):
			saved = push.save_subscription(endpoint, device="The second tab")

		self.assertEqual(saved, {"saved": True, "devices": 1})
		self.assertEqual(looked, [False, True])
		self.assertEqual(push.my_devices()["devices"][0]["device"], "The second tab")

	def test_only_your_own_browser_can_be_removed(self):
		endpoint = self._subscribe(OWNER, "mine")
		frappe.set_user(DESK)
		self.assertEqual(push.remove_subscription(endpoint), {"removed": False})
		frappe.set_user(OWNER)
		self.assertEqual(push.remove_subscription(endpoint), {"removed": True})
		self.assertEqual(push.remove_subscription(endpoint), {"removed": False})
		self.assertEqual(push.my_devices(), {"devices": [], "count": 0})

	# ---- a reminder is raised ------------------------------------------------ #
	def test_a_reminder_pushes_once_to_each_of_that_persons_devices(self):
		phone = self._subscribe(OWNER, "phone")
		laptop = self._subscribe(OWNER, "laptop")
		with patch("frappe.enqueue", side_effect=_run_now) as enqueue:
			self._remind(OWNER)
			self._remind(DESK)  # has no device

		(job,) = _push_jobs(enqueue)
		self.assertEqual(job.kwargs, {"queue": "short", "enqueue_after_commit": True, "user": OWNER})
		self.assertCountEqual([call.args[0] for call in self.post.call_args_list], [phone, laptop])
		for call in self.post.call_args_list:
			self.assertFalse(call.kwargs.get("data"))
			self.assertNotIn("json", call.kwargs)
			headers = call.kwargs["headers"]
			self.assertEqual(headers["TTL"], "86400")
			self.assertEqual(headers["Urgency"], "normal")
			self.assertEqual(headers["Content-Length"], "0")
			self.assertTrue(headers["Authorization"].startswith("vapid t="))
			self.assertEqual(call.kwargs["timeout"], 10)
			self.assertIs(call.kwargs["allow_redirects"], False)

	def test_a_reminder_is_saved_even_when_the_push_cannot_be_queued(self):
		self._subscribe(OWNER)

		def queue_is_down(method, **kwargs):
			if method == PUSH_JOB:
				raise RuntimeError("the queue is down")

		with patch("frappe.enqueue", side_effect=queue_is_down), patch("frappe.log_error") as log_error:
			reminder = self._remind(OWNER)
		self.assertTrue(frappe.db.exists("Notification Log", reminder.name))
		log_error.assert_called_once()
		self.post.assert_not_called()

	def test_reminders_raised_by_other_tests_never_push(self):
		self._subscribe(OWNER)
		frappe.flags.push_in_test = False
		with patch("frappe.enqueue", side_effect=_run_now) as enqueue:
			self._remind(OWNER)
		self.assertEqual(_push_jobs(enqueue), [])
		self.post.assert_not_called()

	# ---- what the push service answers --------------------------------------- #
	def test_a_delivered_push_is_stamped_and_clears_earlier_failures(self):
		self._subscribe(OWNER)
		frappe.db.set_value("Push Subscription", self._device(OWNER).name, "failures", 3)
		self.assertEqual(push.send_to_user(OWNER), {"sent": 1, "failed": 0})

		device = self._device(OWNER)
		self.assertTrue(device.last_sent_on)
		self.assertEqual(device.failures, 0)
		frappe.set_user(OWNER)
		self.assertEqual(push.my_devices()["devices"][0]["last_sent_on"], str(device.last_sent_on))

	def test_a_browser_that_dropped_its_subscription_is_forgotten_at_once(self):
		for status in (404, 410):
			with self.subTest(status=status), patch("frappe.log_error") as log_error:
				self._subscribe(OWNER)
				self.post.return_value = _answer(status)
				self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
				self.assertIsNone(self._device(OWNER))
				log_error.assert_not_called()  # an uninstalled app is not an error

	def test_a_device_that_keeps_failing_is_forgotten_after_five_tries(self):
		self._subscribe(OWNER)
		self.post.return_value = _answer(500)
		with patch("frappe.log_error") as log_error:
			for failures in (1, 2, 3, 4):
				self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
				self.assertEqual(self._device(OWNER).failures, failures)
			self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
		self.assertIsNone(self._device(OWNER))
		self.assertEqual(log_error.call_count, 5)

	def test_a_network_error_is_a_failure_and_is_never_raised(self):
		self._subscribe(OWNER)
		self.post.side_effect = requests.ConnectionError("no route to host")
		with patch("frappe.log_error") as log_error:
			self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
		self.assertEqual(self._device(OWNER).failures, 1)
		log_error.assert_called_once()

	def test_being_sent_somewhere_else_is_a_failure_not_followed(self):
		self._subscribe(OWNER)
		self.post.return_value = _answer(302)
		with patch("frappe.log_error"):
			self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
		self.assertEqual(self._device(OWNER).failures, 1)

	def test_one_dead_device_does_not_stop_the_others(self):
		dead = self._subscribe(OWNER, "dead")
		alive = self._subscribe(OWNER, "alive")
		self.post.side_effect = lambda url, **kwargs: _answer(410 if url == dead else 201)
		self.assertEqual(push.send_to_user(OWNER), {"sent": 1, "failed": 1})
		left = frappe.get_all("Push Subscription", filters={"user": OWNER}, pluck="endpoint")
		self.assertEqual(left, [alive])

	def test_a_stored_address_that_is_not_a_push_service_is_never_called(self):
		self._subscribe(OWNER)
		frappe.db.set_value(
			"Push Subscription", self._device(OWNER).name, "endpoint", "https://127.0.0.1/admin"
		)
		self.assertEqual(push.send_to_user(OWNER), {"sent": 0, "failed": 1})
		self.post.assert_not_called()
		self.assertIsNone(self._device(OWNER))

	def test_a_login_that_was_switched_off_is_not_pushed_to(self):
		self._subscribe(DESK)
		frappe.db.set_value("User", DESK, "enabled", 0)
		self.addCleanup(frappe.db.set_value, "User", DESK, "enabled", 1)
		self.assertEqual(push.send_to_user(DESK), {"sent": 0, "failed": 0})
		self.post.assert_not_called()

	# ---- what the phone is told ---------------------------------------------- #
	def test_the_phone_gets_its_own_reminders_only_as_plain_text(self):
		reminder = self._remind(
			OWNER,
			subject="<b>2 session pack(s)</b> expiring or nearly used up",
			email_content=(
				"Asha Rao — 10 Sessions: 1 left, expires 2026-12-14<br>"
				"Vikram &amp; Co — 5 Sessions: 0 left, expires 2026-12-12"
			),
			document_type="Pack Purchase",
		)
		self._remind(DESK, subject="1 enquiry follow-up(s) due", document_type="Enquiry")

		frappe.set_user(OWNER)
		result = push.latest()
		self.assertEqual(result["unread"], 1)
		(item,) = result["items"]
		self.assertEqual(
			item,
			{
				"name": reminder.name,
				"title": "2 session pack(s) expiring or nearly used up",
				"body": (
					"Asha Rao — 10 Sessions: 1 left, expires 2026-12-14\n"
					"Vikram & Co — 5 Sessions: 0 left, expires 2026-12-12"
				),
				"url": "/packs",
				"created": str(frappe.db.get_value("Notification Log", reminder.name, "creation")),
			},
		)

	def test_each_reminder_opens_its_own_screen(self):
		reminders = (
			("4 payment(s) to collect — ₹ 12,000.00 outstanding", None, "/collections"),
			("3 membership(s) due for renewal within 7 days", "Membership", "/renewals"),
			("2 session pack(s) expiring or nearly used up", "Pack Purchase", "/packs"),
			("1 enquiry follow-up(s) due", "Enquiry", "/enquiries"),
			("5 member(s) not seen in 14+ days", "Member", "/churn-risk"),
			("2 member(s) due for re-assessment", "Fitness Assessment", "/assessments"),
			("1 equipment reminder(s): services due or warranties ending", "Equipment", "/equipment"),
			("Rent is ready to check", "Expense", "/expenses"),
			("A task was assigned to you", "ToDo", "/dashboard"),
			(push.TEST_SUBJECT, None, "/dashboard"),
		)
		for subject, document_type, _ in reminders:
			self._remind(OWNER, subject=subject, document_type=document_type)

		frappe.set_user(OWNER)
		opened = {item["title"]: item["url"] for item in push.latest(limit=20)["items"]}
		self.assertEqual(opened, {subject: screen for subject, _, screen in reminders})
		# The money-owed digest stamps no document type, so its wording is all there
		# is to go on. If that wording changes, this is where it must be followed.
		self.assertIn(push.DUES_WORDS, inspect.getsource(collections.notify_dues))

	def test_newest_first_unread_and_recent_only_and_nothing_is_marked_read(self):
		for number in (1, 2, 3, 4, 5):
			self._remind(OWNER, subject=f"Reminder {number}")
		stale = self._remind(OWNER, subject="From the day before yesterday")
		frappe.db.set_value(
			"Notification Log",
			stale.name,
			"creation",
			add_to_date(now_datetime(), hours=-25),
			update_modified=False,
		)
		seen = self._remind(OWNER, subject="Already read in the app")
		frappe.db.set_value("Notification Log", seen.name, "read", 1)

		frappe.set_user(OWNER)
		result = push.latest()
		self.assertEqual([i["title"] for i in result["items"]], ["Reminder 5", "Reminder 4", "Reminder 3"])
		self.assertEqual(result["unread"], 5)
		self.assertEqual(len(push.latest(limit=2)["items"]), 2)
		self.assertEqual(push.latest()["unread"], 5)  # asking marks nothing read

	def test_a_long_reminder_is_cut_short_for_the_phone(self):
		lines = "".join(f"<p>Member number {n} — 2026-12-{n:02d}</p>" for n in range(1, 21))
		self._remind(OWNER, email_content=lines)
		frappe.set_user(OWNER)
		body = push.latest()["items"][0]["body"]
		self.assertTrue(body.startswith("Member number 1 — 2026-12-01\nMember number 2 — 2026-12-02\n"))
		self.assertEqual(len(body), 180)
		self.assertTrue(body.endswith("…"))

	# ---- the test button ------------------------------------------------------ #
	def test_the_test_button_saves_the_reminder_before_the_one_push_leaves(self):
		self._subscribe(OWNER)
		frappe.set_user(OWNER)

		def phone_asks_at_once(url, **kwargs):
			# The phone fetches the words as the push lands; they must be saved by then.
			self.commit.assert_called()
			return _answer(201)

		self.post.side_effect = phone_asks_at_once
		with patch("frappe.enqueue", side_effect=_run_now) as enqueue:
			self.assertEqual(push.send_test(), {"sent": 1, "failed": 0})

		self.assertEqual(_push_jobs(enqueue), [])  # sent in the request, not queued again
		self.assertEqual(self.post.call_count, 1)
		(item,) = push.latest()["items"]
		self.assertEqual(item["title"], "Notifications are working on this device.")
		self.assertEqual(item["url"], "/dashboard")

	def test_the_test_button_claims_nothing_when_there_is_no_device(self):
		frappe.set_user(OWNER)
		self.assertEqual(push.send_test(), {"sent": 0, "failed": 0})
		self.assertEqual(push.latest(), {"items": [], "unread": 0})
		self.post.assert_not_called()

	# ---- who may ---------------------------------------------------------------- #
	def test_a_guest_is_refused_everything(self):
		frappe.set_user("Guest")
		for name, call in (
			("get_public_key", push.get_public_key),
			("save_subscription", lambda: push.save_subscription(FCM + "guest")),
			("remove_subscription", lambda: push.remove_subscription(FCM + "guest")),
			("my_devices", push.my_devices),
			("latest", push.latest),
			("send_test", push.send_test),
		):
			with self.subTest(method=name), self.assertRaises(frappe.PermissionError):
				call()

	def test_front_desk_staff_can_subscribe(self):
		frappe.set_user(DESK)
		self.assertTrue(push.get_public_key()["public_key"])
		saved = push.save_subscription(FCM + "desk", "p256dh-key", "auth-secret", "Safari on iPhone")
		self.assertEqual(saved, {"saved": True, "devices": 1})
		self.assertEqual(push.my_devices()["devices"][0]["device"], "Safari on iPhone")

	def test_what_is_callable_from_a_browser_and_how(self):
		callable_from_a_browser = {
			push.get_public_key: None,
			push.save_subscription: ["POST"],
			push.remove_subscription: ["POST"],
			push.my_devices: None,
			push.latest: None,
			push.send_test: ["POST"],
		}
		for method, post_only in callable_from_a_browser.items():
			with self.subTest(method=method.__name__):
				self.assertIn(method, frappe.whitelisted)
				self.assertNotIn(method, frappe.guest_methods)
				if post_only:
					self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[method], post_only)
		for internal in (push.send_to_user, push.on_notification_log):
			self.assertNotIn(internal, frappe.whitelisted)
