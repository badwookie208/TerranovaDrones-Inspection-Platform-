"""Customer deliverable shipping — v1 of the "last-mile" path.

The platform produces two deliverable artifacts per site:

* ``<site>/deliverable/<short_id>-inspection-report.pdf`` (from
  :mod:`tnv.report`)
* ``<site>/deliverable/<short_id>-customer-portal.html`` (from
  :mod:`tnv.customer_portal`) — single-file, self-contained, with
  base64-embedded thumbnails so it's emailable + USB-distributable

PR #73 closes the "we can produce the file, but how do we get it to
the customer" gap that the technician assessment flagged as the
single biggest missing surface. Two channels:

* :mod:`tnv.delivery.s3_link` — upload the artifacts to S3 and
  generate a pre-signed GET URL whose TTL is read from
  ``customer.toml``'s ``[delivery].secure_link_ttl_days`` field.
* :mod:`tnv.delivery.email` — SMTP send with either the signed
  link in the body OR the HTML attached directly (depending on
  whether S3 was used / whether the file is under the SMTP
  attachment cap).

Both channels emit ``deliverable.egressed`` to the site's audit log
on success — the existing event type the DLP framework reserves for
"a deliverable left the platform." Provenance baked in: every
shipment is tied to a specific ``customer_slug`` + ``deliverable_path``
+ ``channel``.

Credentials posture
-------------------

* AWS creds come from boto3's default chain (env vars / instance
  profile / ``~/.aws/credentials`` / ``AWS_PROFILE``). Never logged.
* SMTP creds come from env vars only: ``TNV_SMTP_HOST``,
  ``TNV_SMTP_PORT``, ``TNV_SMTP_USER``, ``TNV_SMTP_PASSWORD``,
  ``TNV_SMTP_FROM``. Same posture as ``ANTHROPIC_API_KEY``.
* No credential value ever flows into a Finding / audit log /
  Streamlit session state — only the channel name, recipient_id
  (customer's email), and signed-URL expiry timestamp.

Strict-mode failures
--------------------

Unlike :mod:`tnv.audit_log.emit` (which never raises so it can't take
down a pipeline), delivery is strict — a real send failure raises so
the operator sees it. The reason is asymmetric risk: a missing audit
entry is recoverable; a silent send failure means the customer
doesn't get the report and we don't know.
"""

from tnv.delivery.s3_link import upload_and_sign
from tnv.delivery.email import send_email

# Note: ``ship`` (the orchestrator function) is intentionally NOT re-exported
# here. Importing it at the package level would overwrite the
# ``tnv.delivery.ship`` submodule attribute and break monkeypatching against
# that submodule's globals — call ``from tnv.delivery.ship import ship``
# directly.
from tnv.delivery.ship import ShipResult

__all__ = [
    "ShipResult",
    "send_email",
    "upload_and_sign",
]
