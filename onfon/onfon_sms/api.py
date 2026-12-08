# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Whitelisted entry points: balance, document recipients and sending."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.core.doctype.sms_settings.sms_settings import check_sms_permission
from frappe.core.doctype.sms_settings.sms_settings import send_sms as frappe_send_sms

from onfon.onfon_sms.client import OnfonGatewayClient
from onfon.onfon_sms.recipients import collect_recipients
from onfon.onfon_sms.sms import send_via_onfon
from onfon.onfon_sms.utils import parse_receiver_list


@frappe.whitelist()
def get_balance() -> list[dict]:
	"""Return the Onfon account balance (Settings > Check Balance button)."""
	frappe.only_for("System Manager")
	return OnfonGatewayClient().get_balance()


@frappe.whitelist()
def send_test_sms(receiver: str, message: str) -> None:
	"""Send a test SMS through Onfon, applying the usual SMS permissions."""
	check_sms_permission()
	send_via_onfon(receiver, message, success_msg=False)


@frappe.whitelist()
def get_sms_recipients(doctype: str, name: str) -> dict:
	"""Numbers found on/around a document, for the "Send SMS" dialog."""
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")

	settings = frappe.get_cached_doc("Onfon SMS Settings")
	sender_ids = [row.sender_id for row in settings.sender_ids if row.sender_id]

	return {
		"recipients": collect_recipients(doc),
		"sender_ids": sender_ids,
		"default_sender_id": settings.default_sender_id,
	}


@frappe.whitelist()
def send_sms_from_document(
	doctype: str, name: str, receivers, message: str, sender_id: str | None = None
) -> dict:
	"""Send an ad-hoc SMS about a document ("Send SMS" dialog on every form)."""
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")

	message = (message or "").strip()
	if not message:
		frappe.throw(_("Message cannot be empty"))

	numbers = parse_receiver_list(receivers)
	if not numbers:
		frappe.throw(_("Please add at least one mobile number"))

	# Goes through Frappe's wrapper: it enforces SMS Settings > Allowed Roles and
	# keeps honouring the "Use Onfon Gateway" switch.
	result = frappe_send_sms(numbers, message, sender_id or "", success_msg=False)
	if isinstance(result, dict):
		return result

	return {"sent": numbers, "failed": {}}
