# PVNXT ticket management implementation

Status: feature branch / staging validation required  
Customer portal: \`help.pvnxt.com\`  
Agent workspace: \`desk.pvnxt.com\`  
Production branch preserved: \`011126-pvnxthelp\`  
Implementation branch: \`feature/pvnxt-ticketing-foundation\`

## Locked product decisions

- All PVNXT customers and visitors can raise a request without registering.
- Customers securely track requests using an email OTP; no customer account is required.
- The product portal is captured for web/AI tickets: Studio, Go, Connect, SCADA, Atlas, Artha and Account & Security.
- One central support queue handles all portals, using portal and category filters.
- The current PVNXT Help portal remains on Vercel and retains its approved design system.
- Frappe Helpdesk is self-hosted on a separate company-managed Linux VPS.
- Channels: portal form, email, WhatsApp and AI-assisted handoff.
- No production deployment, DNS change, VPS installation or live credential change is included in this branch.

## Architecture

1. \`help.pvnxt.com\`: existing static help centre, guest ticket form and guest request tracker.
2. \`api/support.js\`: Vercel server-side gateway with allow-listed actions. Frappe API credentials are server-only environment variables.
3. \`frappe_app/pvnxt_support\`: companion Frappe app for guest APIs, OTP/session security, ticket metadata, WhatsApp bridge and admin UI customisation.
4. Frappe Helpdesk v16: persistent ticket records, agent/customer conversations, assignments, statuses and SLA operations.
5. Optional Frappe WhatsApp app: official Meta webhook, WA Account/Profile/Message handling. PVNXT links its message records to Helpdesk tickets.
6. \`desk.pvnxt.com\`: branded Frappe agent/admin workspace.

The Helpdesk \`develop\` branch currently tracks the Frappe 17 development line. Use Helpdesk \`version-16\` with Frappe Framework v16 for the proposed production line. Confirm the chosen container image/tag during staging deployment.

## What is in this branch

### PVNXT Help frontend

- The Contact form submits to \`/api/support\`; it no longer opens a \`mailto:\` draft.
- The form collects customer, portal, category, issue type, subject, description, optional project reference and platform.
- AI assistant handoff pre-fills the question and assistant answer; the visitor must review and press **Send request**.
- \`requests.html\` is a no-login tracker. It sends an email OTP, lists tickets for the verified email, shows customer-visible conversation messages and allows customer replies.
- The API gateway uses an HttpOnly, Secure, SameSite=Lax session cookie scoped to \`/api/support\`.
- Browser-originated tickets can only identify Web or AI. The browser cannot claim Email or WhatsApp as a trusted source channel.

### Vercel API gateway

File: \`api/support.js\`

Allow-listed actions:
- \`create\`
- \`request_code\`
- \`verify_code\`
- \`list\`
- \`detail\`
- \`reply\`
- \`logout\`

The gateway validates input, limits request body size, verifies Origin, uses HTTPS for the Frappe upstream, refuses redirects, uses a timeout and does not expose upstream credentials to the browser.

### Frappe companion app

Location: \`frappe_app/pvnxt_support\`

- Adds random public references: \`PV-YYYY-XXXXXXXXXXXXXXXX\`. Internal Frappe document IDs are not exposed to customers.
- Adds PVNXT portal, category, issue type, source channel, project reference, platform, customer name and phone fields.
- Creates guest tickets, confirms by email, issues OTPs, establishes guest sessions, returns customer-visible messages and accepts customer replies.
- Backfills public references to existing tickets in batches during migration.
- Generates public references for email-created tickets through a Helpdesk document hook.
- Adds PVNXT colour overrides for the Frappe desk.
- Creates tickets only when the default ticket type and configured Central Support team exist; otherwise it fails with a setup error.

## Guest security model

- A ticket reference is an identifier, not an authorisation secret.
- A customer must verify control of the email address before listing, reading or replying to tickets.
- OTPs are six digits, cryptographically generated, hashed with the site encryption key, single-use and expire after ten minutes.
- A maximum of five OTP attempts is allowed; request and verification endpoints are rate limited by Redis counters.
- Guest sessions are random opaque tokens. Only the SHA-256 digest is stored in Frappe cache, with a seven-day expiry.
- The Vercel gateway sets the session in an HttpOnly, Secure, SameSite=Lax cookie. The token is never returned to frontend JavaScript.
- Every ticket list/detail/reply call filters by the verified email. Internal notes and unrelated customer records are not returned.
- Guest replies use Helpdesk's customer-reply method so its reopen and agent-notification behaviour is retained.
- Attachments from the web form are not enabled yet. Do not expose a file input before private upload, file-type/size validation and malware scanning are implemented.
- Do not log OTP values, guest tokens, email addresses or full ticket content.

## Vercel environment variables

Set these in the Vercel project settings, never in Git:

- \`PVNXT_SUPPORT_API_URL=https://desk.pvnxt.com\`
- \`PVNXT_SUPPORT_API_KEY=<dedicated Frappe service-user API key>\`
- \`PVNXT_SUPPORT_API_SECRET=<matching API secret>\`
- \`PVNXT_HELP_ALLOWED_ORIGINS=https://help.pvnxt.com\`
- Optional: \`PVNXT_SUPPORT_TIMEOUT_MS=12000\`

For Vercel preview deployments, add the exact preview origin to the allow-list. Do not use a wildcard Origin.

## Frappe staging installation

The app install guide is in \`frappe_app/pvnxt_support/README.md\`.

Prerequisites:
- Frappe Framework v16 and Frappe Helpdesk v16 (\`version-16\` branch).
- A Linux VPS with the Frappe production stack, TLS and backups.
- Existing \`HD Team\` called Central Support (or update the site config).
- A default Helpdesk ticket type and priority.
- SMTP/IMAP mailbox access for support email.

Set protected site configuration:

\`\`\`json
{
  "pvnxt_support_agent_group": "Central Support"
}
\`\`\`

Create a dedicated Frappe API service user with both:
- \`PVNXT Support Gateway\`
- \`Agent\` (active Helpdesk agent role)

Add the service user to Central Support and generate its API key/secret. The Agent role is required because Helpdesk's native insert rules otherwise replace a guest's \`raised_by\` address with the API user. Do not use Administrator API credentials.

Copy \`frappe_app/pvnxt_support\` into the bench \`apps/pvnxt_support\` directory, install it with pip, then run \`bench install-app\`, \`bench migrate\`, \`bench build\` and restart the bench. Use the detailed commands in the app README.

## Channel configuration

### Portal form
Implemented in Contact page → Vercel gateway → Frappe guest API. The customer confirms the form before the ticket is created. Ticket confirmation is sent to the supplied email.

### Email
Use Helpdesk's native incoming and outgoing email account configuration. Native incoming emails create tickets; the PVNXT hook assigns a public reference and marks the source channel Email. Test reply threading, sender parsing and SPF/DKIM/DMARC.

### WhatsApp
The companion app listens to the official Frappe WhatsApp \`WA Message\` DocType's \`on_submit\` event. Incoming messages create or update tickets and link WA Message records to the corresponding HD Ticket. Agents get a **Reply on WhatsApp** action.

Configuration requires:
- Frappe WhatsApp app installed on the same compatible Frappe v16 site.
- Meta Business App, WhatsApp Business Account, phone number and access token.
- Verify token and App Secret configured in Frappe WhatsApp Settings.
- Webhook URL \`https://desk.pvnxt.com/api/method/whatsapp.whatsapp.webhook.handler\`.
- \`messages\` webhook subscription and a default WA Account.

Customers can prefix a message with a portal, for example \`Studio: proposal is not loading\`. Otherwise, the bridge asks them to choose a portal. A customer can send \`email: name@example.com\` to link a real email, receive a tracking confirmation and use the guest tracker. WhatsApp-only conversations remain trackable in the linked WhatsApp thread and show a public reference to the customer.

Meta messaging fees and approved-template/24-hour customer-service-window rules still apply.

### AI assistant
Ask Us continues to answer only from the approved guide content. Its **Raise a request** link passes the customer's question and the assistant response to the Contact form. The visitor must review and confirm; the ticket is marked AI. No silent/background ticket creation occurs.

## Ticket data

Portal values:
- Studio
- Go
- Connect
- SCADA
- Atlas
- Artha
- Account & Security

Categories:
- Login and access
- Account
- Project
- Technical issue
- Payment and billing
- Installation
- Plant monitoring
- Feature request
- Other

Issue types: Question, Bug, Incident, Request.  
Platform: Web browser, Android, iOS, Not sure.  
Source channel: Web, Email, WhatsApp, AI.

Mobile OS is a platform field, not a separate PVNXT portal.

## Automated checks

GitHub Actions runs:
- Frontend/config syntax checks.
- Vercel support API tests with a mocked Frappe upstream (no live calls).
- Python compile checks for the companion Frappe app.

These checks do not replace staging integration tests against a real Frappe v16 site and Meta/SMTP credentials.

## Staging acceptance gates

- Guest can submit a ticket without an account.
- Ticket receives a random public reference and email confirmation.
- A visitor cannot list/read/reply to a ticket until email verification succeeds.
- Expired, reused and brute-forced OTPs fail.
- One email cannot access tickets belonging to another email.
- Customer replies appear in the same Helpdesk ticket and internal notes remain private.
- Email inbound and reply threading pass end-to-end tests.
- WhatsApp inbound messages create/link tickets; agent replies are delivered and appended to the ticket conversation.
- WhatsApp email capture enables OTP-based web tracking.
- AI handoff pre-fills context and creates a ticket only after confirmation.
- Admin workspace shows portal and channel filters and has the PVNXT brand overrides.
- Keyboard navigation and mobile layout pass at 390px; RTL and translation are checked.
- Backups and restore have been tested on staging.
- AGPL-3.0 network-use obligations are reviewed before production.

## Current deployment boundary

The code is committed to a feature branch only. It has not been installed on a Terranxt VPS, connected to Meta/SMTP, or deployed to the production Vercel project. Until the Frappe app is installed and Vercel environment variables are configured, the public ticket form intentionally returns a setup message instead of pretending a ticket was created.
