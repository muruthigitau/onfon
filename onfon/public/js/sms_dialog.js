// Copyright (c) 2026, David Gitau and contributors
// For license information, please see license.txt

/**
 * "Send SMS" action on every form.
 *
 * Prefills the phone numbers found on the document (phone fields, linked Contact,
 * linked Address), lets the user edit them or add more, and sends the message
 * through the configured Onfon gateway.
 */

const SMS_SEGMENT_LENGTH = { gsm: 160, unicode: 70 };

// No point offering the dialog on logs/settings screens.
const SKIP_DOCTYPES = ["SMS Log", "SMS Settings", "Onfon SMS Settings", "Error Log"];

$(document).on("app_ready", function () {
	$(document).on("form-refresh", function (event, frm) {
		add_send_sms_button(frm);
	});
});

function add_send_sms_button(frm) {
	if (!frm || !frm.doc || frm.is_new() || frm.__onfon_sms_button) {
		return;
	}
	if (SKIP_DOCTYPES.includes(frm.doctype) || (frm.meta && frm.meta.issingle)) {
		return;
	}

	frm.__onfon_sms_button = true;
	frm.add_custom_button(__("Send SMS"), () => show_sms_dialog(frm));
}

function show_sms_dialog(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Send SMS: {0}", [frm.docname]),
		size: "large",
		fields: [
			{
				fieldtype: "Table",
				fieldname: "recipients",
				label: __("Recipients"),
				in_place_edit: true,
				data: [],
				fields: [
					{
						fieldname: "mobile_no",
						fieldtype: "Data",
						label: __("Mobile Number"),
						in_list_view: 1,
						reqd: 1,
						columns: 6,
					},
					{
						fieldname: "label",
						fieldtype: "Data",
						label: __("Source"),
						in_list_view: 1,
						read_only: 1,
						columns: 4,
					},
				],
			},
			{ fieldname: "sender_id", fieldtype: "Select", label: __("Sender ID"), hidden: 1 },
			{
				fieldname: "message",
				fieldtype: "Small Text",
				label: __("Message"),
				reqd: 1,
			},
			{ fieldname: "counter", fieldtype: "HTML" },
		],
		primary_action_label: __("Send"),
		primary_action(values) {
			send_sms(dialog, frm, values);
		},
	});

	dialog.show();
	load_recipients(dialog, frm);

	dialog.set_secondary_action_label(__("Detect from Document"));
	dialog.set_secondary_action(() => load_recipients(dialog, frm));

	dialog.fields_dict.message.$input.on("input", () => update_counter(dialog));
	update_counter(dialog);
}

function load_recipients(dialog, frm) {
	frappe.call({
		method: "onfon.onfon_sms.api.get_sms_recipients",
		args: { doctype: frm.doctype, name: frm.docname },
		freeze: true,
		callback: (r) => {
			const payload = r.message || {};
			const recipients = payload.recipients || [];

			const table = dialog.fields_dict.recipients;
			table.df.data = recipients.map((row) => ({
				mobile_no: row.number,
				label: row.label,
			}));
			table.grid.refresh();

			set_sender_options(dialog, payload);

			if (!recipients.length) {
				frappe.show_alert({
					message: __("No phone number found on this document - add one manually"),
					indicator: "orange",
				});
			}
		},
	});
}

function set_sender_options(dialog, payload) {
	const options = [
		...new Set([payload.default_sender_id, ...(payload.sender_ids || [])].filter(Boolean)),
	];
	if (!options.length) {
		return;
	}

	const field = dialog.fields_dict.sender_id;
	field.df.hidden = 0;
	field.df.options = [""].concat(options).join("\n");
	field.refresh();
	dialog.set_value("sender_id", payload.default_sender_id || options[0]);
}

function update_counter(dialog) {
	const value = dialog.get_value("message") || "";
	const is_unicode = /[^\x00-\x7f]/.test(value);
	const limit = is_unicode ? SMS_SEGMENT_LENGTH.unicode : SMS_SEGMENT_LENGTH.gsm;
	const segments = value.length ? Math.ceil(value.length / limit) : 0;

	dialog.fields_dict.counter.$wrapper.html(
		`<p class="text-muted small">${__("{0} characters, {1} SMS ({2})", [
			value.length,
			segments,
			is_unicode ? __("unicode") : __("GSM"),
		])}</p>`
	);
}

function send_sms(dialog, frm, values) {
	const receivers = (values.recipients || [])
		.map((row) => (row.mobile_no || "").trim())
		.filter(Boolean);
	const message = (values.message || "").trim();

	if (!receivers.length) {
		frappe.msgprint(__("Add at least one mobile number"));
		return;
	}
	if (!message) {
		frappe.msgprint(__("Message cannot be empty"));
		return;
	}

	frappe.call({
		method: "onfon.onfon_sms.api.send_sms_from_document",
		args: {
			doctype: frm.doctype,
			name: frm.docname,
			receivers: JSON.stringify(receivers),
			message: message,
			sender_id: values.sender_id || "",
		},
		freeze: true,
		freeze_message: __("Sending SMS..."),
		callback: (r) => {
			const result = r.message || {};
			const failed = Object.keys(result.failed || {});

			if (failed.length) {
				frappe.msgprint({
					title: __("SMS partially sent"),
					message: __("Could not send to: {0}", [failed.join(", ")]),
					indicator: "orange",
				});
			} else {
				frappe.show_alert({
					message: __("SMS sent to {0} number(s)", [receivers.length]),
					indicator: "green",
				});
			}

			dialog.hide();
		},
	});
}
