# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Helpers for the Onfon SMS gateway.

The Onfon gateway takes an array of `MessageParameters` (one object per
recipient) instead of the single `message` / `receiver` pair Frappe's core SMS
gateway expects, so numbers have to be normalised and the recipients have to be
chunked into batches before they are handed to the client.
"""

from __future__ import annotations

import json
import re

import frappe
from frappe import _

DEFAULT_COUNTRY_CODE = "254"
MIN_DIGITS = 10  # a dialable E.164 mobile number is at least country code + 7 digits
MAX_DIGITS = 15  # E.164 upper bound
MAX_NATIONAL_DIGITS = 9  # national number without the trunk prefix, e.g. 703012012

_SEPARATORS = re.compile(r"[\s\-()./]")
_NON_GSM_CHARS = re.compile(r"[^\x00-\x7f]")


def parse_receiver_list(receiver_list: str | list | tuple | None) -> list[str]:
	"""Return the raw recipients from the many shapes Frappe callers pass in.

	`frappe.core.doctype.sms_settings.sms_settings.send_sms` is whitelisted, so
	`receiver_list` may arrive as a JSON encoded string, a single number or a
	real list.
	"""
	if receiver_list is None:
		return []

	if isinstance(receiver_list, str):
		value = receiver_list.strip()
		if not value:
			return []
		try:
			decoded = json.loads(value)
		except ValueError:
			return [value]
		return parse_receiver_list(decoded)

	if isinstance(receiver_list, (list, tuple, set)):
		return [str(item) for item in receiver_list if str(item or "").strip()]

	return [str(receiver_list)]


def normalize_number(number: str | None, default_country_code: str = DEFAULT_COUNTRY_CODE) -> str | None:
	"""Return the number in the `2547XXXXXXXX` form Onfon expects, or None."""
	number = _SEPARATORS.sub("", str(number or "").strip())

	if number.startswith("+"):
		number = number[1:]
	elif number.startswith("00"):
		number = number[2:]

	if not number.isdigit():
		return None

	country_code = str(default_country_code or "").lstrip("+")
	if country_code.isdigit() and not (number.startswith(country_code) and len(number) > len(country_code)):
		if number.startswith("0"):
			number = country_code + number[1:]
		elif len(number) <= MAX_NATIONAL_DIGITS:
			# Local number without the trunk prefix, e.g. 703012012
			number = country_code + number

	if not MIN_DIGITS <= len(number) <= MAX_DIGITS:
		return None

	return number


def normalize_receiver_list(
	receiver_list: str | list | tuple | None,
	default_country_code: str = DEFAULT_COUNTRY_CODE,
) -> tuple[list[str], list[str]]:
	"""Return `(valid_numbers, invalid_numbers)` preserving the caller's order."""
	valid: list[str] = []
	invalid: list[str] = []
	seen: set[str] = set()

	for raw in parse_receiver_list(receiver_list):
		number = normalize_number(raw, default_country_code)
		if not number:
			invalid.append(raw)
			continue
		if number in seen:
			continue
		seen.add(number)
		valid.append(number)

	return valid, invalid


def is_unicode_message(message: str | None) -> bool:
	"""True when the text needs a unicode (UCS-2) SMS."""
	return bool(message) and bool(_NON_GSM_CHARS.search(message))


def chunked(items: list, size: int) -> list[list]:
	"""Split `items` into batches of at most `size` entries."""
	size = max(int(size or 1), 1)
	return [items[index : index + size] for index in range(0, len(items), size)]


def resolve_sender_id(settings, sender_name: str | None = None) -> str:
	"""Pick the sender id for a request.

	An explicitly requested sender must be one of the approved sender ids
	configured in Onfon SMS Settings - the gateway rejects unknown senders, so
	fail early with a clear message instead of a gateway error.
	"""
	approved = [row.sender_id for row in settings.get("sender_ids") or [] if row.sender_id]

	sender_name = (sender_name or "").strip()
	if sender_name:
		if not approved or sender_name in approved:
			return sender_name
		frappe.throw(
			_("Sender ID {0} is not configured in Onfon SMS Settings. Approved sender IDs: {1}").format(
				frappe.bold(sender_name), ", ".join(approved)
			)
		)

	if settings.default_sender_id:
		return settings.default_sender_id
	if approved:
		return approved[0]

	frappe.throw(_("Please set a Default Sender ID in Onfon SMS Settings"))
