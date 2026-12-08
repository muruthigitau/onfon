### Onfon SMS

Advanced SMS integration for the Frappe Framework that routes the framework's
entire SMS stack through the [Onfon Media](https://www.docs.onfonmedia.co.ke/rest/sms/)
gateway.

Frappe's built-in gateway posts **one request per recipient** because its gateway
template exposes a single `message` parameter and a single `receiver` parameter.
Onfon instead accepts a `MessageParameters` array (`[{"Number": ..., "Text": ...}]`),
which that template cannot express. This app overrides the `send_sms` hook, so
every existing caller keeps working:

- `frappe.core.doctype.sms_settings.sms_settings.send_sms` (whitelisted API)
- ERPNext **SMS Center**
- `Notification` with channel `SMS`
- any custom `send_sms(...)` caller

The permission check (`SMS Settings > Allowed Roles`), the standard **SMS Log**
doctype and the SMS Center UI are reused as-is. Recipients passed to one call are
batched into a single `SendBulkSMS` request (configurable batch size).

Enable it with the **Use Onfon Gateway** checkbox on **SMS Settings** (see below);
until then Frappe's own gateway keeps handling SMS.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch develop
bench install-app onfon
```

### Configuration

Open **Onfon SMS Settings** (System Manager) and fill in:

| Field | Notes |
| --- | --- |
| API Base URL | Defaults to `https://api.onfonmedia.co.ke/v1/sms`. |
| API Key | ApiKey issued by Onfon. Sent both as the `AccessKey` header and as `ApiKey` in the body. |
| Client ID | ClientId issued by Onfon (sent in the body). |
| Default Sender ID | Approved `SenderId`. |
| Approved Sender IDs | Optional list of sender IDs callers may pass explicitly. |
| Default Country Code | Used to normalise local numbers (`0703012012` → `254703012012`). |
| Batch Size / Timeout / Retries | Advanced transport settings. |

Use **Check Balance** and **Send Test SMS** from the form.

### Turning Onfon on

The switch lives on Frappe's own **SMS Settings** (System Manager) as the
**Use Onfon Gateway** checkbox — off by default, so installing the app changes
nothing until it is ticked.

When it is ticked (and on every save with it ticked) the gateway fields are filled
from `Onfon SMS Settings`:

- `SMS Gateway URL` → `<API Base URL>/SendBulkSMS`
- `Message Parameter` → `MessageParameters`, `Receiver Parameter` → `Number`,
  `Use POST` → checked
- static parameters → `AccessKey` (header) plus `ApiKey`, `ClientId`, `SenderId`

`Message Parameter` and `Receiver Parameter` are no longer mandatory, because
Onfon takes a `MessageParameters` array instead of a single message/receiver pair.
The checkbox is read by the `send_sms` hook, so it is the only switch to flip;
SMS Settings stays authoritative for **Allowed Roles**.

### Sending SMS from any form

Every saved document gets a **Send SMS** button in the toolbar (same idea as
`Send Email`). The dialog:

- prefills every number it can find around the document:
  - phone-ish fields on the document itself (`mobile_no`, `phone`, `cell_number`,
    `whatsapp_number`, or any `Phone`/`Mobile` field) and phone child tables such
    as `Contact Phone`;
  - linked **Contact** records (explicit `Contact` link fields and contacts linked
    through `Dynamic Link`, which covers Customer/Supplier/Lead/Employee/…);
  - linked **Address** records (`phone`);
- lets you edit a number, delete it, or add extra rows manually
  (*Detect from Document* re-runs the detection);
- has a message box with a live character/segment counter (GSM 160, unicode 70)
  and, when approved sender IDs exist, a **Sender ID** picker;
- sends everything in one `SendBulkSMS` request and reports any number that failed.

Permissions: the user needs read access to the document **and** one of the roles in
`SMS Settings > Allowed Roles` (the usual `check_sms_permission`).

### Behaviour notes

- Numbers are normalised and de-duplicated before sending; invalid numbers are
  reported and skipped.
- Unicode (`IsUnicode`) is detected per message unless auto-detection is off.
- HTTP 200 with a non-zero `ErrorCode` counts as a failure.
- Retries happen **only** when the request never reached the gateway or the
  gateway answered 429/502/503/504 — timeouts are not retried so a paid message
  is never sent twice.
- Every send writes the standard **SMS Log**; no additional log doctype is used.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/onfon
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade
### CI

This app can use GitHub Actions for CI. The following workflows are configured:

- CI: Installs this app and runs unit tests on every push to `develop` branch.
- Linters: Runs [Frappe Semgrep Rules](https://github.com/frappe/semgrep-rules) and [pip-audit](https://pypi.org/project/pip-audit/) on every pull request.


### License

agpl-3.0
