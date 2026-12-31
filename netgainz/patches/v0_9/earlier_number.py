# Copyright (c) 2026, Quantslate Solutions and contributors
# For license information, please see license.txt
"""Add Sales Invoice.earlier_number, which the invoice list and paper read."""

from netgainz.net_gainz.operations.renumbering import ensure_earlier_number


def execute():
	ensure_earlier_number()
