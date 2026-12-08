# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Extend Frappe's own SMS Settings with the Onfon gateway.

The overridden `send_sms` (see `onfon.onfon_sms.sms`) talks to Onfon directly, so
the generic gateway template is not used for sending. SMS Settings is still where
users expect to pick a gateway, so it gets a **Use Onfon Gateway** checkbox; when
ticked, the fields below are filled from `Onfon SMS Settings` instead of asking
for the same values twice.
"""

from __future__ import annotations

import frappe

ONFON_SWITCH_FIELD = "use_onfon"

# Onfon takes an array of message objects instead of a single message/receiver pair.
MESSAGE_PARAMETER = "MessageParameters"
RECEIVER_PARAMETER = "Number"


def validate(doc, method: str | None = None) -> None:
	"""`SMS Settings` validate hook - mirror the Onfon configuration."""
	if not doc.get(ONFON_SWITCH_FIELD):
		return

	apply_onfon_defaults(doc)


def apply_onfon_defaults(doc, settings=None) -> None:
	"""Fill the gateway fields (and static parameters) from Onfon SMS Settings."""
	settings = settings or frappe.get_cached_doc("Onfon SMS Settings")
	api_key = settings.get_password("api_key", raise_exception=False) or ""

	doc.sms_gateway_url = settings.send_url()
	doc.message_parameter = MESSAGE_PARAMETER
	doc.receiver_parameter = RECEIVER_PARAMETER
	doc.use_post = 1

	static_parameters = [
		{"parameter": "AccessKey", "value": api_key, "header": 1},
		{"parameter": "ApiKey", "value": api_key},
		{"parameter": "ClientId", "value": settings.client_id or ""},
		{"parameter": "SenderId", "value": settings.default_sender_id or ""},
	]

	existing = {row.parameter: row for row in doc.get("parameters") or [] if row.parameter}
	for row in static_parameters:
		if row["parameter"] in existing:
			existing[row["parameter"]].update(row)
			continue
		doc.append("parameters", row)
