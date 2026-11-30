"""Bridge Frappe WhatsApp messages to PVNXT Helpdesk tickets."""
from __future__ import annotations

import html
import re

import frappe
from frappe import _
from helpdesk.utils import is_agent

PORTALS = {
    "studio": "Studio",
    "go": "Go",
    "connect": "Connect",
    "scada": "SCADA",
    "atlas": "Atlas",
    "artha": "Artha",
    "account": "Account & Security",
}
PORTAL_RE = re.compile(r"^\s*(studio|go|connect|scada|atlas|artha|account)\s*[:\-]\s*(.*)$", re.I)
EMAIL_CAPTURE_RE = re.compile(r"^\s*email\s*:\s*([^\s@]+@[^\s@]+\.[^\s@]+)\s*$", re.I)


def _safe_message(doc) -> str:
    message = str(doc.get("message") or "").strip()
    if message:
        return message[:5000]
    media = doc.get("mime_type") or "media"
    return f"[Customer sent a {media} attachment via WhatsApp. Open the linked WhatsApp message to view it.]"


def _portal_message(message: str) -> tuple[str | None, str]:
    match = PORTAL_RE.match(message or "")
    if not match:
        return None, (message or "").strip()
    key = match.group(1).lower()
    return PORTALS[key], (match.group(2) or "").strip()


def _portal_only(message: str) -> str | None:
    key = (message or "").strip().lower()
    return PORTALS.get(key)


def _profile_for_message(message_doc):
    if not frappe.db.exists("DocType", "WA Profile"):
        return None
    if not message_doc.get("to"):
        return None
    return frappe.get_doc("WA Profile", message_doc.to)


def _find_active_ticket(profile_name: str):
    rows = frappe.get_all(
        "HD Ticket",
        filters={
            "pvnxt_whatsapp_profile": profile_name,
            "pvnxt_source_channel": "WhatsApp",
            "status": ["not in", ["Closed", "Resolved"]],
        },
        fields=["name"],
        order_by="modified desc",
        limit_page_length=1,
    )
    return frappe.get_doc("HD Ticket", rows[0].name) if rows else None


def _ticket_reference(ticket) -> str:
    return ticket.get("pvnxt_public_reference") or ticket.name


def _new_ticket(profile, message: str, portal: str | None):
    config = frappe.local.conf or {}
    ticket_type = frappe.db.get_single_value("HD Settings", "default_ticket_type")
    if not ticket_type:
        frappe.throw(_("Set the default ticket type in Helpdesk settings before accepting WhatsApp requests."))
    team = config.get("pvnxt_support_agent_group")
    if not team or not frappe.db.exists("HD Team", team):
        frappe.throw(_("Configure pvnxt_support_agent_group with an existing HD Team, such as Central Support."))

    # This is an intentionally non-deliverable identifier. WhatsApp replies are
    # sent through WA Message; email tracking is only available after the customer
    # submits a real email address through the guest help portal.
    wa_id = profile.wa_id or re.sub(r"\D", "", profile.phone_number or "")
    raised_by = f"wa-{wa_id}@whatsapp.invalid"
    portal_name, issue = _portal_message(message)
    if portal_name:
        portal = portal_name
    elif not portal and _portal_only(message):
        portal = _portal_only(message)
    description = issue or (
        f"Customer selected {portal}. Awaiting issue details."
        if portal and _portal_only(message)
        else message
    ) or "Customer started a support conversation on WhatsApp."

    doc = frappe.get_doc(
        {
            "doctype": "HD Ticket",
            "subject": f"WhatsApp support — {portal or 'Portal not specified'}",
            "description": html.escape(description).replace("\n", "<br>"),
            "raised_by": raised_by,
            "source": "Portal",
            "via_customer_portal": 1,
            "ticket_type": ticket_type,
            "agent_group": team,
            "pvnxt_source_channel": "WhatsApp",
            "pvnxt_whatsapp_profile": profile.name,
            "pvnxt_phone": profile.phone_number,
            "pvnxt_contact_name": profile.profile_name or profile.phone_number,
            "pvnxt_portal": portal or "",
            "pvnxt_issue_type": "Question",
        }
    )
    doc.insert(ignore_permissions=True)
    return doc


def _add_communication(ticket, message: str, direction: str, sender: str):
    if not message:
        return
    communication = frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": "Chat",
            "sent_or_received": direction,
            "subject": f"WhatsApp: {ticket.subject}",
            "sender": sender,
            "content": html.escape(message).replace("\n", "<br>"),
            "status": "Linked",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket.name,
        }
    )
    communication.insert(ignore_permissions=True)



def _capture_email_for_ticket(ticket, profile, body: str) -> bool:
    match = EMAIL_CAPTURE_RE.match(body or "")
    if not match:
        return False
    email = match.group(1).lower()
    frappe.db.set_value("HD Ticket", ticket.name, "raised_by", email, update_modified=True)
    try:
        frappe.sendmail(
            recipients=[email],
            subject="PVNXT WhatsApp support request: " + _ticket_reference(ticket),
            message=(
                "<p>We linked your WhatsApp support conversation to this email address.</p>"
                "<p><b>Ticket reference:</b> " + html.escape(_ticket_reference(ticket)) + "</p>"
                "<p>To view updates or reply, open <a href='https://help.pvnxt.com/requests.html'>PVNXT Help – Track requests</a> "
                "and verify this email address.</p>"
            ),
            reference_doctype="HD Ticket",
            reference_name=ticket.name,
        )
    except Exception:
        frappe.log_error(
            title="PVNXT WhatsApp email-link confirmation failed",
            message=_ticket_reference(ticket),
        )
    _add_communication(ticket, "Customer supplied an email address for ticket tracking.", "Received", profile.phone_number)
    return True

def _send_whatsapp(profile, account, message: str, ticket):
    outgoing = frappe.get_doc(
        {
            "doctype": "WA Message",
            "direction": "Outgoing",
            "to": profile.name,
            "whatsapp_account": account,
            "message": message,
            "reference_doctype": "HD Ticket",
            "reference_docname": ticket.name,
        }
    )
    outgoing.flags.ignore_permissions = True
    outgoing.insert(ignore_permissions=True)
    outgoing.submit()
    return outgoing


def on_message_submit(message_doc, method=None):
    """Link incoming and outgoing WA Message records to their HD Ticket."""
    if message_doc.get("reference_doctype") == "HD Ticket" and message_doc.get("reference_docname"):
        ticket = frappe.get_doc("HD Ticket", message_doc.reference_docname)
        if message_doc.direction == "Outgoing":
            _add_communication(ticket, _safe_message(message_doc), "Sent", frappe.session.user)
        return

    if message_doc.direction != "Incoming":
        return

    profile = _profile_for_message(message_doc)
    if not profile:
        return

    body = _safe_message(message_doc)
    portal_choice = _portal_only(body)
    prefixed_portal, prefixed_issue = _portal_message(body)
    ticket = _find_active_ticket(profile.name)

    if ticket and _capture_email_for_ticket(ticket, profile, body):
        message_doc.db_set("reference_doctype", "HD Ticket", update_modified=False)
        message_doc.db_set("reference_docname", ticket.name, update_modified=False)
        _send_whatsapp(
            profile,
            message_doc.whatsapp_account,
            "Thanks. We’ve emailed a secure link to track this request. Open it and verify your email to view ticket updates.",
            ticket,
        )
        return

    selected_portal = prefixed_portal or portal_choice
    if ticket and not ticket.get("pvnxt_portal") and selected_portal:
        ticket.db_set("pvnxt_portal", selected_portal)
        ticket.db_set("subject", f"WhatsApp support — {selected_portal}")
        # Preserve the issue text when a customer replies with "Studio: …"
        # instead of sending the portal name as a separate message.
        _add_communication(ticket, prefixed_issue if prefixed_portal and prefixed_issue else body, "Received", profile.phone_number)
        message_doc.db_set("reference_doctype", "HD Ticket", update_modified=False)
        message_doc.db_set("reference_docname", ticket.name, update_modified=False)
        acknowledgement = (
            f"Thanks. I’ve linked request {_ticket_reference(ticket)} to {selected_portal} and added your issue details. Our support team will reply here."
            if prefixed_portal and prefixed_issue
            else f"Thanks. I’ve linked request {_ticket_reference(ticket)} to {selected_portal}. Please send the issue details here."
        )
        _send_whatsapp(profile, message_doc.whatsapp_account, acknowledgement, ticket)
        return

    if not ticket:
        ticket = _new_ticket(profile, body, None)
        message_doc.db_set("reference_doctype", "HD Ticket", update_modified=False)
        message_doc.db_set("reference_docname", ticket.name, update_modified=False)
        email_linked = _capture_email_for_ticket(ticket, profile, body)
        if email_linked:
            ack = (
                f"Thanks. We’ve linked request {_ticket_reference(ticket)} to your email. "
                "Check your inbox for the secure tracking instructions."
            )
        elif not ticket.get("pvnxt_portal"):
            ack = (
                f"We’ve received your request. Reference: {_ticket_reference(ticket)}. "
                "To help us route it, reply with the PVNXT portal name: Studio, Go, Connect, SCADA, Atlas, Artha or Account. "
                "You can then continue describing the issue here."
            )
        elif portal_choice or (prefixed_portal and not prefixed_issue):
            ack = (
                f"Thanks. You selected {ticket.get('pvnxt_portal')}. "
                "Please describe the issue or tell us what you need help with in your next message."
            )
        else:
            ack = f"We’ve received your {ticket.get('pvnxt_portal')} request. Reference: {_ticket_reference(ticket)}. Our support team will reply here."
        _send_whatsapp(profile, message_doc.whatsapp_account, ack, ticket)
        return

    _add_communication(ticket, body, "Received", profile.phone_number)
    message_doc.db_set("reference_doctype", "HD Ticket", update_modified=False)
    message_doc.db_set("reference_docname", ticket.name, update_modified=False)


@frappe.whitelist()
def send_reply(ticket: str, message: str):
    """Send a staff reply through the WhatsApp account attached to the ticket."""
    if not is_agent():
        frappe.throw(_("Only support agents can send WhatsApp replies."), frappe.PermissionError)
    frappe.has_permission("HD Ticket", "write", ticket, throw=True)
    doc = frappe.get_doc("HD Ticket", ticket)
    if doc.get("pvnxt_source_channel") != "WhatsApp" or not doc.get("pvnxt_whatsapp_profile"):
        frappe.throw(_("This ticket is not linked to a WhatsApp conversation."))

    message = str(message or "").strip()[:4000]
    if not message:
        frappe.throw(_("Enter a reply before sending."))

    profile = frappe.get_doc("WA Profile", doc.pvnxt_whatsapp_profile)
    account = frappe.get_cached_value("WA Profile", profile.name, "whatsapp_account")
    if not account:
        frappe.throw(_("The WhatsApp contact has no linked WhatsApp account."))

    outgoing = _send_whatsapp(profile, account, message, doc)
    return {"sent": True, "message": outgoing.name}
