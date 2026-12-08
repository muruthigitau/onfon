# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class OnfonSMSSettings(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from onfon.onfon_sms.doctype.onfon_sender_id.onfon_sender_id import OnfonSenderID

		api_base_url: DF.Data
		api_key: DF.Password | None
		auto_detect_unicode: DF.Check
		batch_size: DF.Int
		client_id: DF.Data
		default_country_code: DF.Data
		default_sender_id: DF.Data
		is_flash: DF.Check
		is_unicode: DF.Check
		max_retries: DF.Int
		request_timeout: DF.Int
		sender_ids: DF.Table[OnfonSenderID]
	# end: auto-generated types

	def validate(self):
		self.validate_base_url()
		self.validate_sender_ids()

	def validate_base_url(self):
		if not (self.api_base_url or "").startswith(("http://", "https://")):
			frappe.throw(_("API Base URL must start with http:// or https://"))

	def validate_sender_ids(self):
		seen = set()
		for row in self.get("sender_ids") or []:
			if not row.sender_id:
				continue
			row.sender_id = row.sender_id.strip()
			if row.sender_id in seen:
				frappe.throw(_("Sender ID {0} is listed more than once").format(row.sender_id))
			seen.add(row.sender_id)

	def send_url(self) -> str:
		"""The SendBulkSMS endpoint, also used to fill Frappe's SMS Settings."""
		return f"{(self.api_base_url or '').rstrip('/')}/SendBulkSMS"
