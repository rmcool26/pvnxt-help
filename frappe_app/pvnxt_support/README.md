# PVNXT Support Frappe app

This is the companion integration app for Frappe Helpdesk. It is kept under
`frappe_app/pvnxt_support` in the PVNXT Help repository during implementation.
It is a standalone Python package that will be moved to its own Git repository
before production deployment.

## Compatibility

- Frappe Framework v16
- Frappe Helpdesk v16 (stable line)
- Python version supported by the selected Frappe v16 Docker image
- The custom API methods require an authenticated Frappe API user with the
  `PVNXT Support Gateway` role. They are deliberately not marked
  `allow_guest=True`.

## Install into an existing Frappe bench

Copy this folder to the bench's `apps/pvnxt_support` directory, then:

```bash
cd /home/frappe/frappe-bench
./env/bin/pip install -e apps/pvnxt_support
bench --site <your-site> install-app pvnxt_support
bench --site <your-site> migrate
```

The app's install hooks create a `PVNXT Support Gateway` role and the ticket
metadata custom fields. Create a dedicated system user, assign only this role,
generate an API key/secret, and configure those credentials in Vercel. Do not
use Administrator credentials in Vercel.

## Site configuration

Set the following in the Frappe site's `site_config.json` (or equivalent
protected site configuration):

```json
{
  "pvnxt_support_agent_group": "Central Support"
}
```

The value must match an existing HD Team name. The default HD Ticket Type and
default priority should be set in Helpdesk settings.

## API methods

The Vercel gateway calls:
- `pvnxt_support.api.guest.create_ticket`
- `pvnxt_support.api.guest.request_access_code`
- `pvnxt_support.api.guest.verify_access_code`
- `pvnxt_support.api.guest.list_my_tickets`
- `pvnxt_support.api.guest.get_ticket`
- `pvnxt_support.api.guest.add_reply`

All methods require authentication and the dedicated role. The gateway is the
only intended caller. Public browser requests must go through `/api/support`.

## Security notes

- OTPs are six digits, hashed in Redis-backed Frappe cache, single-use, and
  expire after 10 minutes. Attempt and resend limits are applied.
- Guest sessions are random opaque tokens. Only a SHA-256 digest is stored in
  Redis-backed cache; sessions expire after seven days.
- Ticket list/detail/reply operations always filter `HD Ticket.raised_by` by
  the email that owns the verified session.
- Ticket reference is not an authorisation secret.
- Guest replies use Helpdesk's `create_communication_via_contact` method so
  Helpdesk's customer-reply and agent-notification flow is preserved.
- Public create calls are limited by the gateway; the app also applies rate
  limits using the Frappe cache. Review limits against expected traffic.
- Attachments are not enabled in this first integration slice. Add a private
  upload/scan/link workflow before exposing customer attachments.
- Email/WhatsApp/AI ingestion must call the same ticket-creation core with
  source channel set by the trusted server connector. Browser calls are fixed
  to the Web source channel.
