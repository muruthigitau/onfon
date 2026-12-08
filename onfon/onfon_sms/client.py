# Copyright (c) 2026, David Gitau and contributors
# For license information, please see license.txt

"""Thin HTTP client for the Onfon Media SMS gateway.

Docs: https://www.docs.onfonmedia.co.ke/rest/sms/

The Onfon API key is sent both as the `AccessKey` header and as `ApiKey` in the
JSON body (or query string for the balance endpoint).
"""

from __future__ import annotations

import time

import frappe
import requests
from frappe import _

DEFAULT_API_BASE_URL = "https://api.onfonmedia.co.ke/v1/sms"
DEFAULT_TIMEOUT = 30

# Only retried when the gateway explicitly refused the request or did not process
# it. Timeouts and generic 5xx are *not* retried: the message may already be
# queued and a retry would send (and bill) it twice.
RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})


class OnfonGatewayError(frappe.ValidationError):
	"""Gateway unreachable, rejected or returned an unreadable response."""


class OnfonGatewayClient:
	def __init__(self, settings=None):
		self.settings = settings or frappe.get_cached_doc("Onfon SMS Settings")
		self.api_base_url = (self.settings.api_base_url or DEFAULT_API_BASE_URL).rstrip("/")
		self.timeout = int(self.settings.request_timeout or DEFAULT_TIMEOUT)
		self.max_retries = max(int(self.settings.max_retries or 0), 0)

	# ------------------------------------------------------------------ public
	def send_bulk_sms(
		self,
		messages: list[dict],
		sender_id: str | None = None,
		is_unicode: bool | None = None,
		is_flash: bool | None = None,
	) -> dict:
		"""Send `[{"Number": ..., "Text": ...}, ...]` in a single request."""
		if not messages:
			frappe.throw(_("No message parameters to send"))

		payload = {
			"SenderId": sender_id or self.settings.default_sender_id,
			"IsUnicode": self._flag(is_unicode, self.settings.is_unicode),
			"IsFlash": self._flag(is_flash, self.settings.is_flash),
			"MessageParameters": messages,
			"ApiKey": self._secret("api_key"),
			"ClientId": self.settings.client_id,
		}

		return self._request("POST", "SendBulkSMS", json=payload)

	# ----------------------------------------------------------------- helpers
	def get_balance(self) -> list[dict]:
		"""Return the gateway balance rows (`PluginType`, `Credits`)."""
		data = self._request("GET", "Balance", params=self.balance_parameters())
		return data.get("Data") or []

	def balance_parameters(self) -> dict:
		return {"ApiKey": self._secret("api_key"), "ClientId": self.settings.client_id}

	@staticmethod
	def _flag(value, fallback) -> bool:
		return bool(fallback if value is None else value)

	def _secret(self, fieldname: str) -> str:
		value = self.settings.get_password(fieldname, raise_exception=False)
		if not value:
			frappe.throw(
				_("Please set {0} in Onfon SMS Settings").format(
					frappe.bold(self.settings.meta.get_label(fieldname))
				)
			)
		return value

	def headers(self) -> dict:
		return {
			"Content-Type": "application/json",
			"Accept": "application/json",
			"AccessKey": self._secret("api_key"),
		}

	def _request(self, method: str, endpoint: str, **kwargs) -> dict:
		url = f"{self.api_base_url}/{endpoint.lstrip('/')}"
		headers = self.headers()

		response = None
		for attempt in range(self.max_retries + 1):
			try:
				response = requests.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
			except requests.RequestException as error:
				if self._should_retry_request(error) and attempt < self.max_retries:
					time.sleep(2**attempt)
					continue
				self._log_failure(endpoint, error)
				raise OnfonGatewayError(
					_("Could not reach the Onfon SMS gateway. Please try again later.")
				) from None

			if response.status_code in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
				time.sleep(2**attempt)
				continue

			break

		return self._parse_response(endpoint, response)

	@staticmethod
	def _should_retry_request(error: Exception) -> bool:
		# A connection error means the request never reached the gateway, unlike a
		# read timeout where it may already be queued.
		return isinstance(error, requests.ConnectionError)

	def _parse_response(self, endpoint: str, response) -> dict:
		if response is None:
			raise OnfonGatewayError(_("No response received from the Onfon SMS gateway"))

		try:
			data = response.json()
		except ValueError:
			self._log_failure(endpoint, f"HTTP {response.status_code}: {response.text[:1000]}")
			raise OnfonGatewayError(
				_("The Onfon SMS gateway returned an invalid response (HTTP {0})").format(
					response.status_code
				)
			) from None

		if not isinstance(data, dict):
			self._log_failure(endpoint, str(data)[:1000])
			raise OnfonGatewayError(_("Unexpected response from the Onfon SMS gateway"))

		error_code = data.get("ErrorCode")
		error_description = data.get("ErrorDescription") or _("Unknown error")

		if response.status_code >= 400 or str(error_code) not in ("0", "None"):
			self._log_failure(
				endpoint,
				f"HTTP {response.status_code}, ErrorCode {error_code}: {error_description}",
			)
			raise OnfonGatewayError(
				_("Onfon SMS gateway rejected the request: {0} (code {1})").format(
					error_description, error_code
				)
			)

		return data

	@staticmethod
	def _log_failure(endpoint: str, error) -> None:
		frappe.log_error(
			title=f"Onfon SMS gateway: {endpoint} failed",
			message=str(error)[:1400],
		)
