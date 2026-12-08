# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Whitelisted entry points: balance check and test send."""

from __future__ import annotations

import frappe
from frappe.core.doctype.sms_settings.sms_settings import check_sms_permission

from onfon.onfon_sms.client import OnfonGatewayClient
from onfon.onfon_sms.sms import send_via_onfon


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
