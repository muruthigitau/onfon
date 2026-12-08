# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Find SMS recipients for any document.

The same idea as Frappe's "Send Email": look at phone-ish fields on the document
itself (including phone child tables such as `Contact Phone`), then at linked
`Contact` records and linked `Address` records. Parties such as
Customer/Supplier/Lead/Employee are covered because their contacts and addresses
link back through `Dynamic Link`.
"""

from __future__ import annotations

import re

import frappe
from frappe import _

from onfon.onfon_sms.utils import normalize_number

PHONE_FIELD_PATTERN = re.compile(r"(mobile|phone|cell|msisdn|telephone|whatsapp)", re.IGNORECASE)
# Only free text fieldtypes are pattern matched; Phone/Mobile always count.
PHONE_FIELDTYPES = ("Data", "Small Text", "Read Only", "Long Text")
MAX_LINKED_RECORDS = 20


def collect_recipients(doc) -> list[dict]:
	"""Return `[{"number": ..., "label": ...}]` candidates for a document."""
	country_code = frappe.get_cached_doc("Onfon SMS Settings").default_country_code
	recipients: list[dict] = []

	def add(number, label):
		normalized = normalize_number(number, country_code)
		if not normalized or any(row["number"] == normalized for row in recipients):
			return
		recipients.append({"number": normalized, "label": label})

	for df in doc.meta.fields:
		if df.fieldtype == "Table":
			child_meta = frappe.get_meta(df.options)
			for row in doc.get(df.fieldname) or []:
				for child_df in child_meta.fields:
					if _is_phone_field(child_df):
						add(row.get(child_df.fieldname), df.label or df.fieldname)
			continue

		if _is_phone_field(df):
			add(doc.get(df.fieldname), df.label or df.fieldname)

	contacts = _linked_records(doc, "Contact", ("name", "mobile_no", "phone"))
	for phone in _contact_phones([contact.name for contact in contacts]):
		add(phone.phone, _("Contact {0}").format(phone.parent))
	for contact in contacts:
		add(contact.mobile_no, _("Contact {0}").format(contact.name))
		add(contact.phone, _("Contact {0}").format(contact.name))

	for address in _linked_records(doc, "Address", ("name", "phone")):
		add(address.phone, _("Address {0}").format(address.name))

	return recipients


def _is_phone_field(df) -> bool:
	if df.fieldtype in ("Phone", "Mobile"):
		return True
	return df.fieldtype in PHONE_FIELDTYPES and bool(PHONE_FIELD_PATTERN.search(df.fieldname))


def _contact_phones(contact_names: list[str]) -> list[dict]:
	"""Phone numbers of contacts, which Frappe keeps in the `Contact Phone` table."""
	if not contact_names:
		return []

	return frappe.get_all(
		"Contact Phone",
		filters={"parent": ["in", contact_names], "parenttype": "Contact"},
		fields=["parent", "phone"],
		limit=MAX_LINKED_RECORDS,
	)


def _linked_records(doc, doctype: str, fields: tuple[str, ...]) -> list[dict]:
	"""Contacts/Addresses linked to `doc` by a Link field or by Dynamic Link."""
	names = set()

	for df in doc.meta.fields:
		if df.fieldtype == "Link" and df.options == doctype and doc.get(df.fieldname):
			names.add(doc.get(df.fieldname))

	if doc.doctype != doctype:
		names.update(
			frappe.get_all(
				"Dynamic Link",
				filters={"link_doctype": doc.doctype, "link_name": doc.name, "parenttype": doctype},
				pluck="parent",
				limit=MAX_LINKED_RECORDS,
			)
		)

	if not names:
		return []

	return frappe.get_all(
		doctype,
		filters={"name": ["in", list(names)]},
		fields=list(fields),
		limit=MAX_LINKED_RECORDS,
	)
