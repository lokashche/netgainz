# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Web push — the daily reminders reach the owner's phone.

**Why this exists.** Every day the app raises in-app reminders — money due, renewals,
packs running out, enquiries to call back, members gone quiet, assessments, equipment
services — as ``Notification Log`` rows. Until now they were seen only by someone who
already had the app open: the one person who did not need reminding.

**No payload, on purpose.** The push itself is EMPTY. It says only "something is
waiting"; the phone's service worker then asks :func:`latest` for the text over the
user's own signed-in session. So a member's name, or what they owe, never passes
through Google's or Apple's push servers — and with nothing to encrypt, this needs
nothing Frappe does not already ship (``jwt`` and ``cryptography`` sign the request,
``requests`` sends it).

**One key pair per site, for good.** A browser subscribes against this site's public
key, and the push service refuses anything not signed with the matching private key.
Replace the pair and every phone stops receiving, with no error anywhere. So it is
made once, on first use, and never again. Only the private key is stored; the public
key is worked out from it on every call, so the two can never disagree.

It is deliberately NOT a field on Business Settings, where the other secrets are.
Frappe deletes a Password field's secret whenever its record is saved with that field
blank, and replaces it whenever the field arrives filled in — so as a field, the key
would last only as long as every future save of the settings (from the app, from
Desk, from a script holding a copy it read earlier) happened to leave it alone. It
sits in the same encrypted store (``__Auth``) under Business Settings' name, where no
form reaches it. That table's primary key is also what makes creation safe when two
requests race: both try to insert, only one row can exist, and both then read it.

**Only real push services are called** — see ``Push Subscription`` for why and which.
"""

import base64
import html
import re
import time

import frappe
import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from frappe.utils import add_to_date, cint, now_datetime
from frappe.utils.password import decrypt, encrypt

from netgainz.net_gainz import permissions
from netgainz.net_gainz.doctype.push_subscription.push_subscription import endpoint_hash, push_host

#: Where the private key sits in ``__Auth``: (doctype, name, fieldname).
KEY_HOLDER = ("Business Settings", "Business Settings", "push_private_key")

#: How long a push service holds a push for a phone that is switched off. The
#: reminders are daily, so yesterday's is stale by the time today's is raised.
TTL_SECONDS = 24 * 60 * 60
#: How long one signed request stays good. Push services refuse more than 24 hours.
TOKEN_SECONDS = 12 * 60 * 60
TIMEOUT_SECONDS = 10
#: The push service says the browser dropped the subscription (app removed, or
#: permission taken back). Normal life, not an error.
GONE = (404, 410)
#: A device that has failed this many times in a row is forgotten.
MAX_FAILURES = 5

#: What :func:`latest` hands the phone: unread reminders this recent, cut this short.
LATEST_HOURS = 24
BODY_CHARACTERS = 180
TEST_SUBJECT = "Notifications are working on this device."

#: The owner-app screen each reminder opens, by the document type its digest stamps.
SCREENS = {
	"Membership": "/renewals",  # renewals.notify_due_renewals
	"Pack Purchase": "/packs",  # packs.notify_pack_alerts
	"Enquiry": "/enquiries",  # enquiries.notify_followups
	"Member": "/churn-risk",  # checkin.notify_absences
	"Fitness Assessment": "/assessments",  # assessments.notify_assessments_due
	"Equipment": "/equipment",  # equipment.notify_equipment_due
	"Expense": "/expenses",  # repeating expenses
}
#: collections.notify_dues stamps no document type; its subject always says this.
DUES_WORDS = "to collect"
DUES_SCREEN = "/collections"
DEFAULT_SCREEN = "/dashboard"

_LINE_ENDS = re.compile(r"<br\s*/?>|</(?:p|div|li|h[1-6])>", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")


# --------------------------------------------------------------------------- #
# the site's key pair
# --------------------------------------------------------------------------- #
def _b64url(raw: bytes) -> str:
	return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _stored_secret(latest=False) -> str | None:
	"""The private key as stored (base64url of its 32 bytes), or None if never made.

	``latest`` reads past this request's own snapshot of the database, so a key that
	another request saved a moment ago is seen.
	"""
	rows = frappe.db.sql(
		"select `password` from `__Auth` where doctype = %s and name = %s and fieldname = %s"
		+ (" lock in share mode" if latest else ""),
		KEY_HOLDER,
	)
	return decrypt(rows[0][0]) if rows and rows[0][0] else None


def _create_secret() -> str:
	"""Make this site's private key — unless another request just has, in which case
	theirs stands and the one made here is thrown away."""
	fresh = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
	# INSERT IGNORE against the table's primary key: of any number of requests racing
	# here, one writes the row; the others wait for it and write nothing.
	frappe.db.sql(
		"insert ignore into `__Auth` (doctype, name, fieldname, `password`, encrypted)"
		" values (%s, %s, %s, %s, 1)",
		(*KEY_HOLDER, encrypt(_b64url(fresh.to_bytes(32, "big")))),
	)
	# The first caller is a browser asking for the public key, which is a read — and
	# Frappe rolls a read back. The key must outlive the request that made it.
	frappe.local.flags.commit = True
	return _stored_secret(latest=True)


def _signing_key() -> ec.EllipticCurvePrivateKey:
	secret = _stored_secret() or _create_secret()
	raw = base64.urlsafe_b64decode(secret + "=" * (-len(secret) % 4))
	return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def _public_key(key: ec.EllipticCurvePrivateKey) -> str:
	"""The public half the way browsers take it: the 65-byte point, base64url."""
	point = key.public_key().public_bytes(
		serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
	)
	return _b64url(point)


def _contact() -> str:
	"""Who a push service can reach about this sender: site config ``push_contact``
	(an email address or a URL) if set, otherwise the site itself.

	The site's own name, not the address of the request in hand: behind the owner app
	that is an internal host, and the background worker has no request at all.
	"""
	contact = (frappe.conf.get("push_contact") or "").strip()
	if contact:
		return contact if ":" in contact else f"mailto:{contact}"
	return f"https://{frappe.local.site}"


def _authorization(origin: str, key: ec.EllipticCurvePrivateKey) -> str:
	"""The signed header that proves to ``origin`` (a push service) that this push
	comes from the site the browser subscribed to."""
	claims = {"aud": origin, "exp": int(time.time()) + TOKEN_SECONDS, "sub": _contact()}
	return f"vapid t={jwt.encode(claims, key, algorithm='ES256')}, k={_public_key(key)}"


# --------------------------------------------------------------------------- #
# what the browser calls — each acts for the signed-in user only
# --------------------------------------------------------------------------- #
def _subscription_name(endpoint, latest=False) -> str | None:
	return frappe.db.get_value(
		"Push Subscription", {"endpoint_hash": endpoint_hash(endpoint)}, "name", for_update=latest
	)


def _write_subscription(name, values) -> None:
	doc = frappe.get_doc("Push Subscription", name) if name else frappe.new_doc("Push Subscription")
	if doc.user != values["user"]:
		# Somebody else's pushes are not part of this person's history with the device.
		doc.last_sent_on = None
	doc.update(values)
	doc.save(ignore_permissions=True)


def _clip(value) -> str | None:
	"""Something the browser sent, cut to what a Data field holds."""
	return str(value).strip()[:140] or None if value else None


@frappe.whitelist()
def get_public_key() -> dict:
	"""Owner/BFF: the key a browser subscribes against."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	return {"public_key": _public_key(_signing_key())}


@frappe.whitelist(methods=["POST"])
def save_subscription(endpoint, p256dh=None, auth=None, device=None) -> dict:
	"""Owner/BFF: remember this browser for the signed-in user.

	Safe to call on every visit: a browser already stored is updated, not added again.
	One that was stored for somebody else moves to the caller — it is the same phone,
	and whoever is signed in on it now is who should hear about reminders.
	"""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	user = frappe.session.user
	endpoint = str(endpoint or "").strip()
	values = {
		"user": user,
		"endpoint": endpoint,
		"p256dh": _clip(p256dh),
		"auth": _clip(auth),
		"device": _clip(device),
		"failures": 0,
	}
	try:
		_write_subscription(_subscription_name(endpoint), values)
	except frappe.UniqueValidationError:
		# Two tabs saved the same browser in the same instant, and the other got
		# there first. Its row IS this browser: take it over, and do not tell the
		# owner about a clash they did nothing to cause.
		frappe.clear_last_message()
		_write_subscription(_subscription_name(endpoint, latest=True), values)
	return {"saved": True, "devices": frappe.db.count("Push Subscription", {"user": user})}


@frappe.whitelist(methods=["POST"])
def remove_subscription(endpoint) -> dict:
	"""Owner/BFF: forget this browser. Only ever the caller's own."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	mine = {"endpoint_hash": endpoint_hash(str(endpoint or "").strip()), "user": frappe.session.user}
	removed = bool(frappe.db.exists("Push Subscription", mine))
	if removed:
		frappe.db.delete("Push Subscription", mine)
	return {"removed": removed}


@frappe.whitelist()
def my_devices() -> dict:
	"""Owner/BFF: the browsers the signed-in user gets reminders on, newest first."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	rows = frappe.get_all(
		"Push Subscription",
		filters={"user": frappe.session.user},
		fields=["name", "device", "creation", "last_sent_on"],
		order_by="creation desc",
		limit_page_length=0,
	)
	devices = [
		{
			"name": r.name,
			"device": r.device,
			"creation": str(r.creation),
			"last_sent_on": str(r.last_sent_on) if r.last_sent_on else None,
		}
		for r in rows
	]
	return {"devices": devices, "count": len(devices)}


def _plain(markup, limit=None) -> str:
	"""A digest's HTML as the plain text a phone's notification can show."""
	text = _TAGS.sub("", _LINE_ENDS.sub("\n", markup or ""))
	lines = (" ".join(line.split()) for line in html.unescape(text).splitlines())
	text = "\n".join(line for line in lines if line)
	if limit and len(text) > limit:
		text = text[: limit - 1].rstrip() + "…"
	return text


def _screen(row) -> str:
	if row.document_type in SCREENS:
		return SCREENS[row.document_type]
	if not row.document_type and DUES_WORDS in (row.subject or "").lower():
		return DUES_SCREEN
	return DEFAULT_SCREEN


@frappe.whitelist()
def latest(limit=3) -> dict:
	"""Service worker: the words for the push that just arrived.

	The signed-in user's own unread reminders from the last day, newest first, as
	plain text, each with the screen it should open. ``unread`` counts all of them,
	not just the ``limit`` returned. Reading this marks nothing as read — the phone
	showing a reminder is not the owner having dealt with it.
	"""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	limit = min(max(cint(limit) or 3, 1), 20)
	mine = {
		"for_user": frappe.session.user,
		"read": 0,
		"creation": [">=", add_to_date(now_datetime(), hours=-LATEST_HOURS)],
	}
	rows = frappe.get_all(
		"Notification Log",
		filters=mine,
		fields=["name", "subject", "email_content", "document_type", "creation"],
		order_by="creation desc",
		limit_page_length=limit,
	)
	items = [
		{
			"name": str(r.name),
			"title": " ".join(_plain(r.subject).split()),
			"body": _plain(r.email_content, BODY_CHARACTERS),
			"url": _screen(r),
			"created": str(r.creation),
		}
		for r in rows
	]
	return {"items": items, "unread": frappe.db.count("Notification Log", mine)}


@frappe.whitelist(methods=["POST"])
def send_test() -> dict:
	"""Owner/BFF: prove the whole path on the caller's own devices — a real reminder
	row, a real push, and the phone fetching the words — in one request."""
	permissions.require_role(permissions.GYM_OWNER, permissions.GYM_STAFF)
	user = frappe.session.user
	if not frappe.db.exists("Push Subscription", {"user": user}):
		# Nothing to prove it on; a reminder saying it works would be untrue.
		return {"sent": 0, "failed": 0}

	log = frappe.new_doc("Notification Log")
	log.update({"for_user": user, "type": "Alert", "subject": TEST_SUBJECT})
	# It is sent right here; the hook would queue a second, identical push.
	log.flags.push_sent_here = True
	log.insert(ignore_permissions=True)
	# The phone asks for the words the moment the push lands, over a connection of
	# its own, and can only be given a row that is already saved for good.
	frappe.db.commit()
	return send_to_user(user)


# --------------------------------------------------------------------------- #
# what the server does when a reminder is raised
# --------------------------------------------------------------------------- #
def on_notification_log(doc, method=None):
	"""``after_insert`` on Notification Log: nudge the phones of whoever it is for.

	Queued for after the commit, for the same reason :func:`send_test` commits first.
	Best-effort by design: a reminder that could not be pushed is still a reminder in
	the app, so nothing here may stop it being saved.
	"""
	try:
		if frappe.flags.in_install or frappe.flags.in_migrate or doc.flags.push_sent_here:
			return
		# Other modules' tests raise reminders for whoever really uses this site, and
		# a test run must not buzz a real phone. test_push switches this on for itself.
		if frappe.flags.in_test and not frappe.flags.push_in_test:
			return
		user = doc.for_user
		if user and frappe.db.exists("Push Subscription", {"user": user}):
			frappe.enqueue(
				"netgainz.net_gainz.push.send_to_user",
				queue="short",
				enqueue_after_commit=True,
				user=user,
			)
	except Exception:
		frappe.log_error(title="A push notification could not be queued")


def send_to_user(user) -> dict:
	"""Send the empty "something is waiting" push to each of ``user``'s devices.

	Never raises: it runs in the background, where the only person an error could
	reach is nobody. What went wrong is in the Error Log.
	"""
	result = {"sent": 0, "failed": 0}
	try:
		_send(user, result)
	except Exception:
		frappe.log_error(title="Push notifications could not be sent")
	return result


def _send(user, result) -> None:
	if not frappe.db.get_value("User", user, "enabled"):
		return
	rows = frappe.get_all(
		"Push Subscription",
		filters={"user": user},
		fields=["name", "endpoint", "failures"],
		limit_page_length=0,
	)
	if not rows:
		return

	key = _signing_key()
	signed = {}  # push service -> its Authorization header; one signature serves them all
	for row in rows:
		host = push_host(row.endpoint)
		if not host:
			# Stored before the rule, or by hand. Never call it.
			frappe.db.delete("Push Subscription", {"name": row.name})
			result["failed"] += 1
			continue
		if host not in signed:
			signed[host] = _authorization(f"https://{host}", key)

		status, problem = None, None
		try:
			response = requests.post(
				row.endpoint,
				data=b"",
				headers={
					"TTL": str(TTL_SECONDS),
					"Urgency": "normal",
					"Content-Length": "0",
					"Authorization": signed[host],
				},
				timeout=TIMEOUT_SECONDS,
				# A push service has no reason to send us elsewhere, and "elsewhere"
				# is exactly what the address check exists to rule out.
				allow_redirects=False,
			)
			status = response.status_code
			problem = f"answered {status}: {(response.text or '')[:300]}"
		except Exception as e:
			problem = f"could not be reached ({type(e).__name__}: {str(e)[:300]})"

		if status and 200 <= status < 300:
			frappe.db.set_value(
				"Push Subscription",
				row.name,
				{"last_sent_on": now_datetime(), "failures": 0},
				update_modified=False,
			)
			result["sent"] += 1
			continue

		result["failed"] += 1
		failures = cint(row.failures) + 1
		if status in GONE or failures >= MAX_FAILURES:
			frappe.db.delete("Push Subscription", {"name": row.name})
		else:
			frappe.db.set_value("Push Subscription", row.name, "failures", failures, update_modified=False)
		if status not in GONE:
			frappe.log_error(
				title="A push notification was not delivered",
				message=f"{host} {problem}\nUser: {user}\nDevice: {row.name} (failure {failures})",
			)
