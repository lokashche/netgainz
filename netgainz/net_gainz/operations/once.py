# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""One tap, one entry.

A phone that loses its signal after the server saved shows "try again", and the second
try would bill or collect twice. Each form sends one ``request_id``; a repeat of it gets
the first answer back instead of a second entry.
"""

from functools import wraps

import frappe

KEPT_FOR = 24 * 60 * 60
RUNNING = b"running"


def once(fn):
	@wraps(fn)
	def wrapper(*args, request_id=None, **kw):
		kw.pop("cmd", None)
		if not request_id:
			return fn(*args, **kw)
		cache = frappe.cache
		key = cache.make_key(f"netgainz_once:{fn.__name__}:{frappe.session.user}:{request_id}")
		if not cache.set(key, RUNNING, nx=True, ex=KEPT_FOR):
			saved = cache.get(key)
			if saved in (None, RUNNING):
				frappe.throw("This entry is already being saved. Wait a moment, then check the list.")
			return frappe.parse_json(saved.decode())
		try:
			result = fn(*args, **kw)
		except Exception:
			cache.delete(key)
			raise
		cache.set(key, frappe.as_json(result), ex=KEPT_FOR)
		return result

	return wrapper
