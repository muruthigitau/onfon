frappe.ui.form.on("Onfon SMS Settings", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}

		frm.add_custom_button(__("Check Balance"), () => {
			frappe.call({
				method: "onfon.onfon_sms.api.get_balance",
				freeze: true,
				freeze_message: __("Fetching balance..."),
				callback: (r) => {
					const rows = r.message || [];
					if (!rows.length) {
						frappe.msgprint(__("No balance information returned"));
						return;
					}
					frappe.msgprint({
						title: __("Onfon Balance"),
						message: rows
							.map(
								(row) =>
									`${frappe.utils.escape_html(
										row.PluginType || __("SMS")
									)}: ${frappe.utils.escape_html(row.Credits || "")}`
							)
							.join("<br>"),
						indicator: "green",
					});
				},
			});
		});

		frm.add_custom_button(__("Send Test SMS"), () => {
			frappe.prompt(
				[
					{
						fieldname: "receiver",
						fieldtype: "Data",
						label: __("Mobile Number"),
						reqd: 1,
					},
					{
						fieldname: "message",
						fieldtype: "Small Text",
						label: __("Message"),
						reqd: 1,
					},
				],
				(values) => {
					frappe.call({
						method: "onfon.onfon_sms.api.send_test_sms",
						args: values,
						freeze: true,
						freeze_message: __("Sending..."),
						callback: () =>
							frappe.show_alert({
								message: __("Test SMS sent"),
								indicator: "green",
							}),
					});
				},
				__("Send Test SMS"),
				__("Send")
			);
		});
	},
});
