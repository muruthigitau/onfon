// Copyright (c) 2026, David Gitau and contributors
// For license information, please see license.txt

frappe.ui.form.on("SMS Settings", {
	use_onfon(frm) {
		fill_from_onfon(frm);
	},

	refresh(frm) {
		if (!frm.doc.use_onfon) {
			return;
		}

		frm.add_custom_button(__("Fill from Onfon Settings"), () => fill_from_onfon(frm));
		frm.dashboard.set_headline(
			__("SMS is sent through Onfon. Fields below are filled from Onfon SMS Settings.")
		);
	},
});

function fill_from_onfon(frm) {
	if (!frm.doc.use_onfon) {
		return;
	}

	// Secrets stay server side: they are written into the static parameters when
	// the form is saved (see onfon/overrides/sms_settings.py).
	frappe.db.get_doc("Onfon SMS Settings", "Onfon SMS Settings").then((settings) => {
		const base_url = (settings.api_base_url || "").replace(/\/+$/, "");
		frm.set_value("sms_gateway_url", `${base_url}/SendBulkSMS`);
		frm.set_value("message_parameter", "MessageParameters");
		frm.set_value("receiver_parameter", "Number");
		frm.set_value("use_post", 1);
		frappe.show_alert({
			message: __(
				"Gateway fields filled from Onfon SMS Settings. Save to apply the parameters."
			),
			indicator: "blue",
		});
	});
}
