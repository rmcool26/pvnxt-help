# PVNXT ticketing implementation baseline

Status: implementation foundation / staging only  
Customer portal: `help.pvnxt.com`  
Agent workspace: `desk.pvnxt.com`  
Existing website branch at time of work: `011126-pvnxthelp`  
Implementation branch: `feature/pvnxt-ticketing-foundation`

## Locked product decisions

- Guest-first support for all PVNXT visitors and customers.
- Portal is required: Studio, Go, Connect, SCADA, Atlas, Artha or Account & Security.
- One central support queue; portal and category filters are used for triage.
- Customer-facing support pages follow the existing PVNXT Help design tokens.
- Frappe Helpdesk is the ticket engine, hosted on a separate company-managed Linux VPS.
- Existing Vercel static help portal remains in place.
- Channels: web form, email, WhatsApp and AI-assisted escalation.
- No live production deployment or production-branch changes are part of this change.

## Repository scope

This repository contains the customer frontend and a Vercel API gateway. The Frappe custom app is a separate deployable component and must be created/installed on the self-hosted Frappe site before ticket creation is enabled.

## Architecture

1. `help.pvnxt.com`: existing Vercel customer knowledge base, request form and guest request tracker.
2. `api/support.js`: server-side allow-listed proxy. It holds the Frappe service credentials in Vercel environment variables; credentials never go to browser JavaScript.
3. `pvnxt_support`: companion Frappe custom app. It implements guest ticket creation, email OTP, guest session lifecycle, ticket list/detail/reply, channel adapters and audit logging.
4. Frappe Helpdesk: persistent tickets, agents, assignment, status, internal notes and SLA workflow.
5. `desk.pvnxt.com`: Frappe agent/admin interface with PVNXT brand treatment.

## Guest security model

- Ticket references are identifiers, not authorisation credentials.
- Ticket history is only returned after email OTP verification.
- The API gateway stores the resulting opaque guest session in an HttpOnly, Secure, SameSite=Lax cookie scoped to `/api/support`.
- The Frappe app must store only a hash of the guest session token, enforce expiry/revocation, bind sessions to the verified email, and check ticket ownership on every request.
- Verification codes must be generated with a cryptographically secure random generator, stored hashed, expire quickly (recommended 10 minutes), have attempt and resend limits, and be single-use.
- Rate limiting must be enforced in the Frappe app using Redis (the Vercel in-memory limit is supplemental only).
- Do not expose internal notes, staff-only fields, private files or customer data belonging to another email.
- Attachments must be size/type checked, malware scanned where available, stored privately and served only after authorisation.
- Add honeypot and server-side input validation; add CAPTCHA/Turnstile only if abuse levels warrant it.
- Do not put email addresses, OTPs, access tokens or ticket contents in application logs.

## Vercel environment variables

Configure in the Vercel project settings; never commit values:

- `PVNXT_SUPPORT_API_URL=https://desk.pvnxt.com`
- `PVNXT_SUPPORT_API_KEY=<least-privilege Frappe service-user key>`
- `PVNXT_SUPPORT_API_SECRET=<matching secret>`
- `PVNXT_HELP_ALLOWED_ORIGINS=https://help.pvnxt.com,https://pvnxt-help.vercel.app`
- Optional: `PVNXT_SUPPORT_TIMEOUT_MS=12000`

The Frappe service account must have only the roles/permissions needed by the `pvnxt_support` methods. If the custom methods are restricted to a dedicated API role, grant that role only.

## Frappe custom app API contract

Implement whitelisted methods in `pvnxt_support.api.guest`:

| Method | Gateway action | Responsibility |
|---|---|---|
| `create_ticket` | `create` | Validate guest submission, create/find Contact, create HD Ticket, send receipt and email verification instructions |
| `request_access_code` | `request_code` | Send email OTP for ticket lookup; do not reveal whether the email has tickets |
| `verify_access_code` | `verify_code` | Validate OTP; create guest session; return safe ticket summaries and opaque session |
| `list_my_tickets` | `list` | List only tickets owned by verified email |
| `get_ticket` | `detail` | Return public fields and conversation only for ticket owned by session email |
| `add_reply` | `reply` | Add customer-visible reply; never accept an internal-note flag from guest input |

### Expected method response shapes

`create_ticket`:
```json
{ "reference": "PV-2026-00124", "created": true, "verification_sent": true }
```

`request_access_code`:
```json
{ "sent": true, "message": "If requests exist for this address, a verification code has been sent." }
```

`verify_access_code` (the gateway removes the session from the JSON response and puts it in an HttpOnly cookie):
```json
{
  "guest_session": "<opaque-random-session>",
  "tickets": [
    { "reference": "PV-2026-00124", "subject": "Unable to access Studio", "portal": "Studio", "status": "Open", "updated_at": "2026-11-30T10:30:00+05:30" }
  ]
}
```

`list_my_tickets`:
```json
{ "tickets": [ { "reference": "PV-2026-00124", "subject": "Unable to access Studio", "portal": "Studio", "status": "Open", "updated_at": "2026-11-30T10:30:00+05:30" } ] }
```

`get_ticket`:
```json
{
  "ticket": {
    "reference": "PV-2026-00124",
    "subject": "Unable to access Studio",
    "portal": "Studio",
    "status": "In progress",
    "created_at": "2026-11-30T10:00:00+05:30",
    "messages": [ { "author": "Support", "message": "We are checking this.", "created_at": "2026-11-30T10:30:00+05:30" } ]
  }
}
```

`add_reply`:
```json
{ "added": true }
```

The Frappe app should translate these stable public references to HD Ticket documents. Do not rely on sequential document names as public ticket references.

## Ticket fields

- portal: studio / go / connect / scada / atlas / artha / account
- category: login_access / account / project / technical / payment / installation / plant_monitoring / feature_request / other
- issue_type: question / bug / incident / request
- source_channel: web / email / whatsapp / ai
- project_reference, platform, customer contact, subject and description
- priority and assigned agent remain staff-managed fields

Mobile OS (Android/iOS) is a platform attribute, not a separate business portal.

## Channel rollout

1. Web form and guest email verification first.
2. Email-to-ticket and reply threading second.
3. WhatsApp via Meta WhatsApp Business Cloud API and Frappe's WhatsApp integration; a bridge must create/append Helpdesk tickets and map wa_id to the correct contact/conversation.
4. AI assistant escalates only after customer confirmation and sends a structured summary to the same create-ticket API.

WhatsApp requires Meta Business onboarding, approved templates where applicable, webhook verification and may incur Meta messaging fees. AI usage has model/API costs.

## Test and release gates

- No secrets in Git, browser bundles or logs.
- Guest can create a ticket without signing in.
- OTP expiry, single use, attempt limits and resend limits work.
- Session cookies are HttpOnly, Secure and SameSite=Lax.
- An email cannot read another customer's tickets.
- Customer replies cannot create internal notes.
- Internal attachments/comments are never returned to guests.
- Email replies thread to the correct ticket.
- WhatsApp identity mapping is verified.
- AI escalations require customer confirmation.
- Keyboard, 390px mobile, RTL and language checks pass.
- Backups are restored in a staging drill.
- Legal review of AGPL-3.0 obligations is completed before deploying modified Helpdesk as a network service.

## Staging checklist

1. Deploy Frappe Helpdesk and install the companion `pvnxt_support` app on a non-production VPS/site.
2. Create a least-privilege service user and API key.
3. Implement the API contract above, then add the four Vercel environment variables.
4. Deploy this branch to a Vercel preview environment and set `PVNXT_HELP_ALLOWED_ORIGINS` to that exact preview origin.
5. Run end-to-end tests with internal test email addresses only.
6. Review the Frappe admin theme/customisation surface before applying full PVNXT branding.
7. Merge only after acceptance tests pass and business owners approve the production rollout.

## Known boundary of this repository

The Vercel API is a secure gateway contract, not the Frappe ticket database itself. Until the companion Frappe app is installed and its methods are deployed, the gateway intentionally returns a setup message rather than pretending a request was submitted.
