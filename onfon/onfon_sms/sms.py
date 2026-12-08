# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""`send_sms` hook that routes Frappe's SMS through the Onfon gateway.

Frappe's core implementation posts one HTTP request per recipient because the
generic gateway template has a single `message` parameter and a single
`receiver` parameter. Onfon instead accepts a `MessageParameters` array, so this
module batches all recipients of a call into a single (or a few) requests while
keeping the standard `SMS Log` doctype and therefore SMS Center, Notification
channels and every other `send_sms` consumer working unchanged.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.core.doctype.sms_settings import sms_settings as frappe_sms_settings
from frappe.utils import nowdate

from onfon.onfon_sms.client import OnfonGatewayClient, OnfonGatewayError
from onfon.onfon_sms.utils import (
	chunked,
	is_unicode_message,
	normalize_number,
	normalize_receiver_list,
	resolve_sender_id,
)
from onfon.overrides.sms_settings import ONFON_SWITCH_FIELD

DEFAULT_BATCH_SIZE = 100


def is_onfon_enabled() -> bool:
	"""`SMS Settings > Use Onfon Gateway` is the single site-wide switch."""
	return bool(frappe.get_cached_doc("SMS Settings").get(ONFON_SWITCH_FIELD))


def send_sms(receiver_list, msg, sender_name: str = "", success_msg: bool = True) -> None:
	"""Replacement for `frappe.core.doctype.sms_settings.sms_settings._send_sms`.

	Registered via the `send_sms` hook, so `frappe.core.doctype.sms_settings.
	sms_settings.send_sms` (and every caller of it) keeps its permission check
	and delegates here. When the Onfon switch is off the call is handed back to
	Frappe's own gateway so the app never becomes a hard dependency.
	"""
	if not is_onfon_enabled():
		return send_via_default_gateway(receiver_list, msg, sender_name, success_msg)

	return send_via_onfon(receiver_list, msg, sender_name, success_msg)


def send_via_default_gateway(receiver_list, msg, sender_name: str = "", success_msg: bool = True) -> None:
	"""Frappe's built-in gateway, re-implemented because calling core `_send_sms`
	would dispatch the `send_sms` hook again and recurse forever.
	"""
	if isinstance(receiver_list, str):
		receiver_list = json.loads(receiver_list)
		if not isinstance(receiver_list, list):
			receiver_list = [receiver_list]

	receiver_list = frappe_sms_settings.validate_receiver_nos(receiver_list)

	arg = {
		"receiver_list": receiver_list,
		"message": frappe.safe_decode(msg).encode("utf-8"),
		"success_msg": success_msg,
	}

	if frappe.db.get_single_value("SMS Settings", "sms_gateway_url"):
		frappe_sms_settings.send_via_gateway(arg)
	else:
		frappe.msgprint(_("Please Update SMS Settings"))


def send_via_onfon(
	receiver_list, msg, sender_name: str = "", success_msg: bool = True, settings=None
) -> dict:
	"""Send via the Onfon gateway; returns `{"sent": [...], "failed": {...}}`."""
	settings = settings or frappe.get_cached_doc("Onfon SMS Settings")
	message = frappe.safe_decode(msg or "").strip()
	if not message:
		frappe.throw(_("Message cannot be empty"))

	receivers, invalid = normalize_receiver_list(receiver_list, settings.default_country_code)
	if invalid:
		frappe.msgprint(
			_("Ignoring invalid mobile numbers: {0}").format(", ".join(invalid)),
			indicator="orange",
			alert=True,
		)
	if not receivers:
		frappe.throw(_("Please enter valid mobile nos"))

	sender_id = resolve_sender_id(settings, sender_name)
	is_unicode = is_unicode_message(message) if settings.auto_detect_unicode else bool(settings.is_unicode)

	client = OnfonGatewayClient(settings)
	sent: list[str] = []
	failed: dict[str, str] = {}

	batch_size = int(settings.batch_size or DEFAULT_BATCH_SIZE)
	for batch in chunked(receivers, batch_size):
		message_parameters = [{"Number": number, "Text": message} for number in batch]

		try:
			response = client.send_bulk_sms(message_parameters, sender_id=sender_id, is_unicode=is_unicode)
		except OnfonGatewayError as error:
			for number in batch:
				failed[number] = str(error)
			continue

		message_ids = _message_ids_by_number(response, settings)
		for number in batch:
			message_id = message_ids.get(number)
			if not message_id:
				failed[number] = response.get("ErrorDescription") or _(
					"The gateway did not accept the message"
				)
				continue
			sent.append(number)

	if sent:
		create_sms_log(
			requested_numbers=receivers,
			sent_numbers=sent,
			message=message,
			sender_id=sender_id,
		)

		if success_msg:
			frappe.msgprint(_("SMS sent successfully"), alert=True)

	if failed:
		failed_msg = _("SMS could not be sent to {0}").format(", ".join(sorted(failed)))
		if not sent:
			frappe.throw(failed_msg)
		frappe.msgprint(failed_msg, indicator="red", alert=True)

	return {"sent": sent, "failed": failed}


def _message_ids_by_number(response: dict, settings) -> dict[str, str]:
	"""Map the gateway's `Data` rows back to normalised mobile numbers."""
	message_ids: dict[str, str] = {}

	for row in response.get("Data") or []:
		if not isinstance(row, dict):
			continue
		number = normalize_number(row.get("MobileNumber") or row.get("Number"), settings.default_country_code)
		message_id = row.get("MessageId")
		if number and message_id:
			message_ids[number] = str(message_id)

	return message_ids


def create_sms_log(
	requested_numbers: list[str],
	sent_numbers: list[str],
	message: str,
	sender_id: str | None = None,
):
	"""Create the standard `SMS Log` record (same shape as Frappe's own)."""
	if not frappe.db.exists("DocType", "SMS Log"):
		return None

	sms_log = frappe.new_doc("SMS Log")
	sms_log.sent_on = nowdate()
	sms_log.sender_name = sender_id
	sms_log.message = message
	sms_log.no_of_requested_sms = len(requested_numbers)
	sms_log.requested_numbers = "\n".join(requested_numbers)
	sms_log.no_of_sent_sms = len(sent_numbers)
	sms_log.sent_to = "\n".join(sent_numbers)
	sms_log.flags.ignore_permissions = True
	sms_log.insert()

	return sms_log
