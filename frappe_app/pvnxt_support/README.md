# PVNXT Support Frappe app

Companion integration for Frappe Helpdesk. The source lives in
\`frappe_app/pvnxt_support\` in the PVNXT Help repository while this feature is
being tested.

## Compatibility

- Frappe Framework v16
- Frappe Helpdesk v16 (use the \`version-16\` branch)
- Python supported by the Frappe v16 image
- Optional WhatsApp channel: install a Frappe WhatsApp app build compatible
  with the same Frappe v16 site. The integration listens to the \`WA Message\`
  DocType and uses its official account/profile/message records.

Do not install the Helpdesk \`develop\` branch on a production v16 site.

## Install on a staging bench

Clone this PVNXT Help branch on the VPS and copy the companion app into the
bench's \`apps\` directory:

\`\`\`bash
git clone --branch feature/pvnxt-ticketing-foundation \\
  https://github.com/rmcool26/pvnxt-help.git /opt/pvnxt-help-src

cp -a /opt/pvnxt-help-src/frappe_app/pvnxt_support \\
  /home/frappe/frappe-bench/apps/pvnxt_support

cd /home/frappe/frappe-bench
./env/bin/pip install -e apps/pvnxt_support

bench --site desk.pvnxt.com install-app pvnxt_support
bench --site desk.pvnxt.com migrate
bench build
bench restart
\`\`\`

The domain and paths above are examples; replace them with your VPS account,
bench path and actual staging site.

## Required site configuration

Set this protected site configuration:

\`\`\`json
{
  "pvnxt_support_agent_group": "Central Support"
}
\`\`\`

The value must match an existing \`HD Team\`. Create the Central Support team
before enabling guest ticket creation. Configure a default ticket type and
priority in Helpdesk settings. The API intentionally fails with a clear setup
error instead of silently creating unassigned tickets.

## Dedicated Vercel service user

Create a dedicated Frappe user for the Vercel server-to-server API. Give it:

- \`PVNXT Support Gateway\` (created by this app).
- \`Agent\` (Helpdesk agent role).

Make the user an active Helpdesk agent and add it to the Central Support team.
The Agent role is important: Helpdesk's ticket insert rules otherwise replace
the supplied guest email with the API user's identity. Do not use the
Administrator API key.

Generate the API key/secret for this user and store them only in Vercel
environment variables.

## Vercel environment variables

- \`PVNXT_SUPPORT_API_URL=https://desk.pvnxt.com\`
- \`PVNXT_SUPPORT_API_KEY=<dedicated service-user API key>\`
- \`PVNXT_SUPPORT_API_SECRET=<matching API secret>\`
- \`PVNXT_HELP_ALLOWED_ORIGINS=https://help.pvnxt.com\`
- Optional: \`PVNXT_SUPPORT_TIMEOUT_MS=12000\`

For a Vercel preview deployment, add that exact preview origin to
\`PVNXT_HELP_ALLOWED_ORIGINS\`. Never commit credentials.

## What the app implements

- HD Ticket metadata: public reference, portal, category, issue type, channel,
  project reference, platform, contact name and phone.
- Random customer-facing ticket references in the form
  \`PV-YYYY-XXXXXXXXXXXXXXXX\`; the underlying Helpdesk document ID is not exposed.
- Server-to-server guest API for create, email OTP, session verification,
  ticket list, ticket details, customer replies and logout.
- OTPs are six digits, stored as hashes, expire after ten minutes, allow a
  maximum of five attempts, and are rate limited using Redis counters.
- Guest sessions are opaque random tokens stored as SHA-256 digests in Redis
  cache; the Vercel gateway returns them only in an HttpOnly, Secure,
  SameSite=Lax cookie.
- Email-created tickets receive public references through Helpdesk document
  hooks. Existing tickets are backfilled in batches during migration.
- PVNXT brand colours and typography-friendly overrides for the Helpdesk desk.

## Email channel

Configure the incoming and outgoing support mailbox in Frappe Helpdesk.
Native inbound email creates HD Tickets; this app assigns public references and
marks the channel as Email. Agent email replies remain native Helpdesk replies.
Confirm inbound threading and SPF/DKIM/DMARC with the mailbox provider.

## WhatsApp channel

The WhatsApp bridge uses the official Frappe WhatsApp app's \`WA Message\`,
\`WA Profile\` and \`WA Account\` records; it does not store Meta credentials in
this app.

1. Install a Frappe WhatsApp app build compatible with the Frappe v16 site.
2. Configure \`WA Settings\`, the Meta app credentials and the WhatsApp Business
   Account in \`WA Account\`.
3. Set the WhatsApp webhook URL to the official Frappe WhatsApp endpoint:
   \`https://desk.pvnxt.com/api/method/whatsapp.whatsapp.webhook.handler\`.
4. Set the webhook verify token and App Secret in \`WA Settings\`; subscribe the
   WhatsApp Business Account to the \`messages\` field.
5. Set a default WhatsApp Account and test inbound/outbound messages.

Incoming messages create or update an HD Ticket and link the WA Message to it.
If a customer starts without naming a portal, the bot asks them to reply with
Studio, Go, Connect, SCADA, Atlas, Artha or Account. A message such as
\`Studio: proposal is not loading\` can identify the portal immediately.
Agents get a **Reply on WhatsApp** action on WhatsApp-origin tickets. The
customer service window and Meta-approved template rules still apply.

A WhatsApp-only ticket initially uses a non-deliverable internal sender address
so Helpdesk does not email the phone-number placeholder. The customer can send
\`email: name@example.com\` in the WhatsApp conversation to link a real email
address; the app then sends a receipt and enables OTP-based tracking in
\`help.pvnxt.com/requests.html\`.

## AI assistant channel

The existing Ask Us assistant still answers from the approved help guides.
After an answer, **Raise a request** opens the guest ticket form with the
question and assistant response prefilled. The visitor reviews and confirms
the form; only then does the ticket get created with source channel AI.

## Current scope and boundaries

- Guest web ticket creation, OTP tracking, conversation display and replies are
  implemented in the PVNXT Help frontend and API gateway.
- Email intake and agent replies use Frappe Helpdesk's native mailbox support.
- WhatsApp integration is implemented against Frappe WhatsApp's message
  lifecycle, but requires Meta credentials, a configured WA Account and a
  staging end-to-end test.
- AI escalation is a customer-confirmed prefilled handoff; it does not create a
  ticket in the background.
- Browser ticket attachments are not enabled in this first slice. Do not
  expose a file input until a private upload, validation and malware-scanning
  flow is added. WhatsApp media remains in the linked WA Message record.
- The app has not been installed on a Terranxt VPS from this workspace. Do not
  enable the Vercel ticket form against production until staging UAT passes.

## Security and licensing

- Guest read/reply methods require an email-verified server-side session and
  enforce ticket ownership by \`raised_by\`.
- Internal notes are stored as Helpdesk comments and are not returned by the
  guest API; only customer conversation Communications are returned.
- Never expose Frappe API credentials in frontend code.
- Frappe Helpdesk is AGPL-3.0. Review AGPL network-use obligations before
  operating a modified Helpdesk service. This companion app's source licence is
  MIT; that does not change the Helpdesk licence.
- Meta WhatsApp messaging may incur charges and template/24-hour service-window
  policies apply.
