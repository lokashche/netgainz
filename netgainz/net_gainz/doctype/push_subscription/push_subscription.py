# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One browser, on one device, that has agreed to be nudged about reminders.

A person signs in on a phone and on the desk computer, so a login has several of
these. Each is written and read only by :mod:`netgainz.net_gainz.push`, which acts
for the signed-in user alone; nobody opens this in Desk but a site administrator.

Two rules live here rather than in that module, so that no other way of writing a
row can get round them:

* **Only a real push service is accepted.** The server later POSTs to the stored
  address. If it took any address a browser handed it, a signed-in user could point
  it at a machine inside the hosting network and have the server call it for them.
* **A device is stored once.** The address runs to hundreds of characters, too long
  for the database to index, so its SHA-256 is what is kept unique.
"""

import hashlib
from urllib.parse import urlsplit

import frappe
from frappe.model.document import Document

#: Chrome, Edge, Brave and Samsung Internet (Google); Firefox (Mozilla).
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
#: Safari (Apple), old Edge (Microsoft), and Mozilla's regional hosts.
PUSH_HOST_ENDINGS = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")
#: Real addresses are a few hundred characters; nothing honest is longer than this.
MAX_ENDPOINT_LENGTH = 2000


def endpoint_hash(endpoint) -> str:
	return hashlib.sha256((endpoint or "").encode()).hexdigest()


def push_host(endpoint) -> str | None:
	"""The push service ``endpoint`` belongs to, or None if the server must not call it.

	Stricter than it looks like it needs to be, because two URL readers can disagree
	about which part of an odd address is the host: anything with a login part
	(``user@host``), a port of its own, a backslash, a space or a non-ASCII character
	is refused outright instead of being interpreted.
	"""
	endpoint = endpoint or ""
	if len(endpoint) > MAX_ENDPOINT_LENGTH:
		return None
	if not all("!" <= char <= "~" and char != "\\" for char in endpoint):
		return None
	try:
		parts = urlsplit(endpoint)
		host, port = (parts.hostname or "").lower(), parts.port
	except ValueError:
		return None
	if parts.scheme != "https" or "@" in parts.netloc or port not in (None, 443):
		return None
	if host in PUSH_HOSTS or host.endswith(PUSH_HOST_ENDINGS):
		return host
	return None


class PushSubscription(Document):
	def validate(self):
		self.endpoint = (self.endpoint or "").strip()
		if not self.endpoint.lower().startswith("https://"):
			frappe.throw(
				"This browser did not give a secure address for notifications, "
				"so they cannot be switched on here."
			)
		if not push_host(self.endpoint):
			frappe.throw(
				"Notifications are not available from this browser yet. "
				"They work in Chrome, Edge, Firefox and Safari."
			)
		self.endpoint_hash = endpoint_hash(self.endpoint)
