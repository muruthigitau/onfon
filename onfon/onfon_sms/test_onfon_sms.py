# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

from typing import ClassVar
from unittest.mock import Mock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from onfon.onfon_sms import sms as onfon_sms
from onfon.onfon_sms.api import get_sms_recipients, send_sms_from_document
from onfon.onfon_sms.recipients import collect_recipients
from onfon.onfon_sms.utils import (
	chunked,
	is_unicode_message,
	normalize_number,
	normalize_receiver_list,
)
from onfon.setup import setup_sms_settings_overrides

SETTINGS_DEFAULTS = {
	"api_base_url": "https://api.onfonmedia.co.ke/v1/sms",
	"client_id": "client-id",
	"api_key": "api-key",
	"default_sender_id": "ONFON",
	"default_country_code": "254",
	"auto_detect_unicode": 1,
	"is_unicode": 0,
	"is_flash": 0,
	"batch_size": 100,
	"request_timeout": 30,
	"max_retries": 0,
}


def configure_settings(**overrides):
	doc = frappe.get_doc("Onfon SMS Settings")
	doc.update({**SETTINGS_DEFAULTS, **overrides})
	doc.save()
	frappe.clear_document_cache("Onfon SMS Settings", "Onfon SMS Settings")
	return doc


def set_use_onfon(use_onfon: bool) -> None:
	"""Toggle the site-wide switch on Frappe's SMS Settings."""
	frappe.db.set_single_value("SMS Settings", "use_onfon", 1 if use_onfon else 0)
	frappe.clear_document_cache("SMS Settings", "SMS Settings")


def fake_response(payload, status_code=200):
	response = Mock()
	response.status_code = status_code
	response.json.return_value = payload
	response.text = str(payload)
	return response


def get_sms_log(message):
	names = frappe.get_all("SMS Log", filters={"message": message}, pluck="name")
	return frappe.get_doc("SMS Log", names[-1])


class TestPhoneNormalization(FrappeTestCase):
	def test_local_numbers_are_prefixed_with_the_country_code(self):
		self.assertEqual(normalize_number("0703 012 012"), "254703012012")
		self.assertEqual(normalize_number("(0703)-012-012"), "254703012012")
		self.assertEqual(normalize_number("703012012"), "254703012012")
		self.assertEqual(normalize_number("+254703012012"), "254703012012")
		self.assertEqual(normalize_number("00254703012012"), "254703012012")

	def test_invalid_numbers_are_rejected(self):
		self.assertIsNone(normalize_number("0703CALLME"))
		self.assertIsNone(normalize_number(""))
		self.assertIsNone(normalize_number("12345"))

	def test_receiver_list_is_deduped_after_normalization(self):
		valid, invalid = normalize_receiver_list('["0703012012", "254703012012", "+254703012013", "abc"]')
		self.assertEqual(valid, ["254703012012", "254703012013"])
		self.assertEqual(invalid, ["abc"])

	def test_single_number_string_is_accepted(self):
		self.assertEqual(normalize_receiver_list("0703012012"), (["254703012012"], []))

	def test_unicode_detection(self):
		self.assertFalse(is_unicode_message("Your order is ready"))
		self.assertTrue(is_unicode_message("Umefika 🎉"))

	def test_chunked_splits_into_batches(self):
		self.assertEqual(chunked(["a", "b", "c"], 2), [["a", "b"], ["c"]])
		self.assertEqual(chunked([], 2), [])


class OnfonTestCase(FrappeTestCase):
	settings_overrides: ClassVar[dict] = {}

	def setUp(self):
		self.settings = configure_settings(**self.settings_overrides)
		set_use_onfon(True)


class TestSendSMS(OnfonTestCase):
	def test_all_recipients_are_sent_in_one_bulk_request(self):
		message = "Bulk send to all recipients"
		response = fake_response(
			{
				"ErrorCode": 0,
				"ErrorDescription": "Success",
				"Data": [
					{"MobileNumber": "254703012012", "MessageId": "id-1"},
					{"MobileNumber": "254703012013", "MessageId": "id-2"},
				],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response) as request:
			onfon_sms.send_sms(["0703012012", "+254703012013"], message)

		args, kwargs = request.call_args
		self.assertEqual(args[0], "POST")
		self.assertTrue(args[1].endswith("/SendBulkSMS"))
		self.assertEqual(kwargs["headers"]["AccessKey"], "api-key")
		self.assertEqual(kwargs["json"]["SenderId"], "ONFON")
		self.assertEqual(kwargs["json"]["ApiKey"], "api-key")
		self.assertEqual(kwargs["json"]["ClientId"], "client-id")
		self.assertFalse(kwargs["json"]["IsUnicode"])
		self.assertEqual(
			kwargs["json"]["MessageParameters"],
			[
				{"Number": "254703012012", "Text": message},
				{"Number": "254703012013", "Text": message},
			],
		)

		sms_log = get_sms_log(message)
		self.assertEqual(sms_log.sent_to.splitlines(), ["254703012012", "254703012013"])
		self.assertEqual(sms_log.requested_numbers.splitlines(), ["254703012012", "254703012013"])
		self.assertEqual(sms_log.no_of_requested_sms, 2)
		self.assertEqual(sms_log.no_of_sent_sms, 2)
		self.assertEqual(sms_log.sender_name, "ONFON")
		self.assertEqual(sms_log.message, message)

	def test_unicode_messages_are_flagged(self):
		response = fake_response(
			{
				"ErrorCode": 0,
				"Data": [{"MobileNumber": "254703012012", "MessageId": "id-1"}],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response) as request:
			onfon_sms.send_sms(["0703012012"], "Hongera 🎉")

		self.assertTrue(request.call_args.kwargs["json"]["IsUnicode"])

	def test_partial_acceptance_only_logs_accepted_numbers(self):
		message = "Partial acceptance"
		response = fake_response(
			{
				"ErrorCode": 0,
				"ErrorDescription": "Success",
				"Data": [{"MobileNumber": "254703012012", "MessageId": "id-1"}],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response):
			onfon_sms.send_sms(["0703012012", "0703012013"], message)

		sms_log = get_sms_log(message)
		self.assertEqual(sms_log.sent_to, "254703012012")
		self.assertEqual(sms_log.no_of_requested_sms, 2)
		self.assertEqual(sms_log.no_of_sent_sms, 1)

	def test_gateway_rejection_raises_when_nothing_was_sent(self):
		response = fake_response({"ErrorCode": 401, "ErrorDescription": "Invalid access key"})

		with patch("onfon.onfon_sms.client.requests.request", return_value=response):
			self.assertRaises(frappe.ValidationError, onfon_sms.send_sms, ["0703012012"], "Hello")

	def test_empty_message_is_rejected(self):
		self.assertRaises(frappe.ValidationError, onfon_sms.send_sms, ["0703012012"], "  ")

	def test_unapproved_sender_id_is_rejected(self):
		configure_settings(sender_ids=[{"sender_id": "APPROVED"}])

		self.assertRaises(
			frappe.ValidationError,
			onfon_sms.send_sms,
			["0703012012"],
			"Hello",
			"NOT-APPROVED",
		)

	def test_approved_sender_id_is_used(self):
		configure_settings(sender_ids=[{"sender_id": "APPROVED"}])
		response = fake_response(
			{
				"ErrorCode": 0,
				"Data": [{"MobileNumber": "254703012012", "MessageId": "id-1"}],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response) as request:
			onfon_sms.send_sms(["0703012012"], "Hello", "APPROVED")

		self.assertEqual(request.call_args.kwargs["json"]["SenderId"], "APPROVED")


class TestBatching(OnfonTestCase):
	settings_overrides: ClassVar[dict] = {"batch_size": 2}

	def test_recipients_are_split_into_configured_batches(self):
		message = "Batched send"

		def response_for(request_kwargs):
			return fake_response(
				{
					"ErrorCode": 0,
					"Data": [
						{"MobileNumber": row["Number"], "MessageId": f"id-{row['Number']}"}
						for row in request_kwargs["json"]["MessageParameters"]
					],
				}
			)

		request = Mock()
		request.side_effect = lambda *args, **kwargs: response_for(kwargs)

		with patch("onfon.onfon_sms.client.requests.request", request):
			onfon_sms.send_sms(["0703012011", "0703012012", "0703012013"], message)

		self.assertEqual(request.call_count, 2)
		self.assertEqual(
			[len(call.kwargs["json"]["MessageParameters"]) for call in request.call_args_list],
			[2, 1],
		)

		sms_log = get_sms_log(message)
		self.assertEqual(sms_log.no_of_requested_sms, 3)
		self.assertEqual(sms_log.no_of_sent_sms, 3)


class TestDisabledSettings(OnfonTestCase):
	def setUp(self):
		super().setUp()
		set_use_onfon(False)

	def test_switch_off_delegates_to_the_frappe_gateway(self):
		with patch("onfon.onfon_sms.sms.send_via_default_gateway") as default_gateway:
			onfon_sms.send_sms(["0703012012"], "Hello", "ANY", True)

		default_gateway.assert_called_once_with(["0703012012"], "Hello", "ANY", True)

	def test_delegation_does_not_reenter_the_hook(self):
		from frappe.core.doctype.sms_settings.sms_settings import send_sms as frappe_send_sms

		with (
			patch("frappe.core.doctype.sms_settings.sms_settings.send_via_gateway") as gateway,
			patch("frappe.db.get_single_value", return_value="https://smsgateway.example/api"),
		):
			frappe_send_sms(["0703012012"], "Hello")

		gateway.assert_called_once()
		self.assertEqual(gateway.call_args.args[0]["receiver_list"], ["0703012012"])


class TestHookIntegration(OnfonTestCase):
	def test_core_send_sms_is_routed_through_onfon(self):
		from frappe.core.doctype.sms_settings.sms_settings import send_sms as frappe_send_sms

		message = "Sent through the core send_sms wrapper"
		response = fake_response(
			{
				"ErrorCode": 0,
				"Data": [{"MobileNumber": "254703012012", "MessageId": "hook-id"}],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response) as request:
			frappe_send_sms("0703012012", message)

		self.assertTrue(request.call_args.args[1].endswith("/SendBulkSMS"))
		self.assertEqual(get_sms_log(message).sent_to, "254703012012")


class TestSMSSettingsOverride(OnfonTestCase):
	def save_sms_settings(self, use_onfon: int):
		sms_settings = frappe.get_doc("SMS Settings")
		sms_settings.sms_gateway_url = "https://generic.example/sms"
		sms_settings.message_parameter = "msg"
		sms_settings.receiver_parameter = "to"
		sms_settings.set("parameters", [])
		sms_settings.use_onfon = use_onfon
		sms_settings.save()
		return sms_settings

	def test_switch_on_fills_the_gateway_fields(self):
		sms_settings = self.save_sms_settings(1)

		self.assertEqual(
			sms_settings.sms_gateway_url,
			"https://api.onfonmedia.co.ke/v1/sms/SendBulkSMS",
		)
		self.assertEqual(sms_settings.message_parameter, "MessageParameters")
		self.assertEqual(sms_settings.receiver_parameter, "Number")
		self.assertEqual(sms_settings.use_post, 1)

		parameters = {row.parameter: row for row in sms_settings.parameters}
		self.assertEqual(parameters["ApiKey"].value, "api-key")
		self.assertEqual(parameters["AccessKey"].value, "api-key")
		self.assertEqual(parameters["AccessKey"].header, 1)
		self.assertEqual(parameters["ClientId"].value, "client-id")
		self.assertEqual(parameters["SenderId"].value, "ONFON")

	def test_switch_off_keeps_the_configured_gateway(self):
		sms_settings = self.save_sms_settings(0)

		self.assertEqual(sms_settings.sms_gateway_url, "https://generic.example/sms")
		self.assertEqual(sms_settings.message_parameter, "msg")
		self.assertEqual(sms_settings.receiver_parameter, "to")
		self.assertFalse([row.parameter for row in sms_settings.parameters])

	def test_static_parameters_are_not_duplicated_on_resave(self):
		sms_settings = self.save_sms_settings(1)
		sms_settings.save()

		parameters = [row.parameter for row in sms_settings.parameters]
		self.assertEqual(len(parameters), len(set(parameters)))

	def test_message_and_receiver_parameters_are_not_mandatory(self):
		meta = frappe.get_meta("SMS Settings")
		self.assertFalse(meta.get_field("message_parameter").reqd)
		self.assertFalse(meta.get_field("receiver_parameter").reqd)

	def test_setup_is_idempotent(self):
		setup_sms_settings_overrides()
		setup_sms_settings_overrides()

		self.assertTrue(frappe.db.exists("Custom Field", {"dt": "SMS Settings", "fieldname": "use_onfon"}))
		self.assertFalse(
			frappe.db.exists("Custom Field", {"dt": "SMS Settings", "fieldname": "onfon_sms_settings"})
		)
		for fieldname in ("message_parameter", "receiver_parameter"):
			self.assertTrue(
				frappe.db.exists(
					"Property Setter",
					{"doc_type": "SMS Settings", "field_name": fieldname, "property": "reqd"},
				)
			)


class TestRecipients(OnfonTestCase):
	def make_contact(self, mobile_no="0703012012", phone=None):
		phone_nos = []
		if mobile_no:
			phone_nos.append(
				{
					"doctype": "Contact Phone",
					"phone": mobile_no,
					"is_primary_mobile_no": 1,
				}
			)
		if phone:
			phone_nos.append({"doctype": "Contact Phone", "phone": phone, "is_primary_phone": 1})

		return frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": "SMS Test Contact",
				"phone_nos": phone_nos,
			}
		).insert()

	def test_phone_fields_on_the_document_are_picked_up(self):
		contact = self.make_contact(mobile_no="0703012012", phone="020 555 1234")

		numbers = [row["number"] for row in collect_recipients(contact)]

		self.assertIn("254703012012", numbers)
		self.assertIn("254205551234", numbers)

	def test_linked_address_phone_is_picked_up(self):
		contact = self.make_contact()
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": "SMS Test Address",
				"address_type": "Billing",
				"address_line1": "1 Test Street",
				"city": "Nairobi",
				"phone": "0703012020",
				"links": [{"link_doctype": "Contact", "link_name": contact.name}],
			}
		).insert()

		numbers = [row["number"] for row in collect_recipients(contact)]

		self.assertIn("254703012020", numbers)

	def test_linked_customer_contact_is_picked_up(self):
		if not frappe.db.exists("DocType", "Customer"):
			self.skipTest("Customer doctype not installed")

		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "SMS Test Customer", "customer_type": "Individual"}
		).insert()
		frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": "SMS Customer Contact",
				"phone_nos": [
					{
						"doctype": "Contact Phone",
						"phone": "0703012030",
						"is_primary_mobile_no": 1,
					}
				],
				"links": [{"link_doctype": "Customer", "link_name": customer.name}],
			}
		).insert()

		numbers = [row["number"] for row in collect_recipients(customer)]

		self.assertIn("254703012030", numbers)

	def test_numbers_are_deduplicated(self):
		contact = self.make_contact(mobile_no="0703012012", phone="254703012012")

		numbers = [row["number"] for row in collect_recipients(contact)]

		self.assertEqual(numbers.count("254703012012"), 1)


class TestDocumentSending(OnfonTestCase):
	def setUp(self):
		super().setUp()
		self.contact = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": "SMS Send Contact",
				"phone_nos": [
					{
						"doctype": "Contact Phone",
						"phone": "0703012012",
						"is_primary_mobile_no": 1,
					}
				],
			}
		).insert()

	def test_recipients_endpoint_returns_numbers_and_senders(self):
		result = get_sms_recipients("Contact", self.contact.name)

		self.assertIn("254703012012", [row["number"] for row in result["recipients"]])
		self.assertEqual(result["default_sender_id"], "ONFON")

	def test_send_from_document_sends_one_bulk_request(self):
		message = "Document SMS"
		response = fake_response(
			{
				"ErrorCode": 0,
				"Data": [
					{"MobileNumber": "254703012012", "MessageId": "id-1"},
					{"MobileNumber": "254703012013", "MessageId": "id-2"},
				],
			}
		)

		with patch("onfon.onfon_sms.client.requests.request", return_value=response) as request:
			result = send_sms_from_document(
				"Contact",
				self.contact.name,
				'["0703012012", "0703012013"]',
				message,
			)

		self.assertEqual(
			request.call_args.kwargs["json"]["MessageParameters"],
			[
				{"Number": "254703012012", "Text": message},
				{"Number": "254703012013", "Text": message},
			],
		)
		self.assertEqual(result["sent"], ["254703012012", "254703012013"])
		self.assertEqual(get_sms_log(message).no_of_sent_sms, 2)

	def test_empty_message_is_rejected(self):
		self.assertRaises(
			frappe.ValidationError,
			send_sms_from_document,
			"Contact",
			self.contact.name,
			'["0703012012"]',
			"   ",
		)

	def test_missing_numbers_are_rejected(self):
		self.assertRaises(
			frappe.ValidationError,
			send_sms_from_document,
			"Contact",
			self.contact.name,
			"[]",
			"Hello",
		)
