# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Install / migrate setup for the Onfon SMS app."""

from __future__ import annotations

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from onfon.overrides.sms_settings import ONFON_SWITCH_FIELD

SMS_SETTINGS = "SMS Settings"

# Onfon does not use Frappe's single message/receiver parameters, so they must
# not be mandatory any more.
NOT_REQUIRED_FIELDS = ("message_parameter", "receiver_parameter")

# An earlier build linked SMS Settings to Onfon SMS Settings; the checkbox replaces it.
OBSOLETE_FIELDS = ("onfon_sms_settings",)


def after_install() -> None:
	setup_sms_settings_overrides()


def after_migrate() -> None:
	setup_sms_settings_overrides()


def setup_sms_settings_overrides() -> None:
	"""Add the Onfon switch to SMS Settings and relax its mandatory fields.

	Runs on install and on every migrate, so existing sites pick the change up
	without a manual step.
	"""
	create_custom_fields(
		{
			SMS_SETTINGS: [
				{
					"fieldname": ONFON_SWITCH_FIELD,
					"label": "Use Onfon Gateway",
					"fieldtype": "Check",
					"default": "0",
					"insert_after": "sms_gateway_url",
					"description": "Send SMS through Onfon. The fields below are filled from Onfon SMS Settings.",
				}
			]
		},
		ignore_validate=True,
	)

	for fieldname in NOT_REQUIRED_FIELDS:
		_unset_mandatory(fieldname)

	for fieldname in OBSOLETE_FIELDS:
		_delete_custom_field(fieldname)


def _unset_mandatory(fieldname: str) -> None:
	name = f"{SMS_SETTINGS}-{fieldname}-reqd"

	if frappe.db.exists("Property Setter", name):
		if frappe.db.get_value("Property Setter", name, "value") != "0":
			frappe.db.set_value("Property Setter", name, "value", "0")
			frappe.clear_cache(doctype=SMS_SETTINGS)
		return

	frappe.make_property_setter(
		{
			"doctype": SMS_SETTINGS,
			"fieldname": fieldname,
			"property": "reqd",
			"value": "0",
			"property_type": "Check",
		}
	)


def _delete_custom_field(fieldname: str) -> None:
	name = frappe.db.get_value("Custom Field", {"dt": SMS_SETTINGS, "fieldname": fieldname}, "name")
	if name:
		frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
