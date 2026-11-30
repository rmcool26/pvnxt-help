"""Authenticated server-to-server API for PVNXT guest ticket flows.

The public visitor never calls these methods directly. The Vercel gateway calls
them with a dedicated Frappe API user holding the PVNXT Support Gateway role.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import secrets
import time

import frappe
from frappe import _
from frappe.utils import now_datetime

PORTALS = {
    "studio": "Studio",
    "go": "Go",
    "connect": "Connect",
    "scada": "SCADA",
    "atlas": "Atlas",
    "artha": "Artha",
    "account": "Account & Security",
}
CATEGORIES = {
    "login_access": "Login and access",
    "account": "Account",
    "project": "Project",
    "technical": "Technical issue",
    "payment": "Payment and billing",
    "installation": "Installation",
    "plant_monitoring": "Plant monitoring",
    "feature_request": "Feature request",
    "other": "Other",
}
ISSUE_TYPES = {
    "question": "Question",
    "bug": "Bug",
    "incident": "Incident",
    "request": "Request",
}
PLATFORMS = {
    "web": "Web browser",
    "android": "Android",
    "ios": "iOS",
    "unknown": "Not sure",
}
OTP_TTL_SECONDS = 600
OTP_RESEND_SECONDS = 60
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
MAX_OTP_ATTEMPTS = 5
MAX_TICKETS_PER_EMAIL = 100
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _assert_gateway():
    user = frappe.session.user
    if user == "Administrator":
        return
    if "PVNXT Support Gateway" not in frappe.get_roles(user):
        frappe.throw(_("Not permitted to use the PVNXT support gateway."), frappe.PermissionError)


def _text(value, limit):
    value = str(value or "")
    value = "".join(ch for ch in value if ch >= " " or ch in "\n\t")
    return value.strip()[:limit]


def _email(value):
    value = _text(value, 254).lower()
    if not EMAIL_RE.match(value):
        frappe.throw(_("Enter a valid email address."), frappe.ValidationError)
    return value


def _rate_limit(key, limit, seconds):
    """Atomic fixed-window rate limiter backed by Redis."""
    cache = frappe.cache()
    bucket = int(time.time() // seconds)
    count_key = "pvnxt_support_rate:" + hashlib.sha256(
        (key + ":" + str(bucket)).encode("utf-8")
    ).hexdigest()
    count = cache.incr(count_key)
    if count == 1:
        cache.expire(count_key, seconds + 2)
    if int(count) > limit:
        frappe.throw(_("Too many requests. Please try again later."), frappe.ValidationError)


def _ip():
    try:
        return _text(frappe.get_request_header("X-PVNXT-Client-IP") or "unknown", 80)
    except Exception:
        return "unknown"


def _cache_get(key):
    value = frappe.cache().get_value(key)
    if isinstance(value, dict):
        return value
    if not value:
        return None
    try:
        return frappe.parse_json(value)
    except Exception:
        return None


def _cache_set(key, value, ttl):
    frappe.cache().set_value(key, frappe.as_json(value), expires_in_sec=ttl)


def _pepper():
    pepper = (frappe.local.conf or {}).get("encryption_key")
    if not pepper:
        frappe.throw(_("Site encryption key is not configured."), frappe.ValidationError)
    return pepper


def _code_digest(email, code):
    raw = email + ":" + code + ":" + _pepper()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _guest_email(session_token):
    if not session_token or len(session_token) > 512:
        frappe.throw(_("Verify your email to view support requests."), frappe.PermissionError)
    data = _cache_get("pvnxt_support_session:" + _token_digest(session_token))
    if not data or not data.get("email"):
        frappe.throw(_("Your support session has expired. Verify your email again."), frappe.PermissionError)
    return _email(data["email"])


def _new_ticket_reference():
    year = now_datetime().year
    for _ in range(10):
        reference = "PV-{0}-{1}".format(year, secrets.token_hex(8).upper())
        if not frappe.db.exists("HD Ticket", {"pvnxt_public_reference": reference}):
            return reference
    frappe.throw(_("Could not allocate a ticket reference. Please retry."), frappe.ValidationError)


def _ticket_reference(doc):
    return doc.get("pvnxt_public_reference") or ""


def _ticket_for_email(reference, email):
    reference = _text(reference, 40).upper()
    if not re.fullmatch(r"PV-20\d{2}-[A-F0-9]{16}", reference):
        frappe.throw(_("Invalid ticket reference."), frappe.ValidationError)
    name = frappe.db.get_value(
        "HD Ticket",
        {"pvnxt_public_reference": reference, "raised_by": email},
        "name",
    )
    if not name:
        frappe.throw(_("Request not found for this verified email."), frappe.PermissionError)
    return frappe.get_doc("HD Ticket", name)


def _plain_text(value):
    value = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(value or ""), flags=re.I | re.S)
    value = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"[ \t]+", " ", value).strip()


def _ticket_summary(doc):
    return {
        "reference": _ticket_reference(doc),
        "subject": doc.subject,
        "portal": doc.get("pvnxt_portal") or "",
        "status": doc.status or "Open",
        "updated_at": str(doc.modified or doc.creation or ""),
    }


@frappe.whitelist()
def create_ticket(
    name=None,
    email=None,
    phone=None,
    portal=None,
    category=None,
    issue_type=None,
    subject=None,
    description=None,
    project_reference=None,
    platform=None,
    source_channel="web",
    source_page=None,
    website=None,
):
    _assert_gateway()
    email = _email(email)
    _rate_limit("create:" + _ip(), 10, 60)
    if _text(website, 200):
        frappe.throw(_("Request could not be accepted."), frappe.ValidationError)

    portal = _text(portal, 24).lower()
    category = _text(category, 40).lower()
    issue_type = _text(issue_type, 24).lower()
    if portal not in PORTALS or category not in CATEGORIES or issue_type not in ISSUE_TYPES:
        frappe.throw(_("Choose a valid portal, category and issue type."), frappe.ValidationError)

    name = _text(name, 120)
    subject = _text(subject, 160)
    description = _text(description, 5000)
    if not name or not subject or not description:
        frappe.throw(_("Name, subject and description are required."), frappe.ValidationError)

    platform = _text(platform, 24).lower()
    if platform not in PLATFORMS and platform:
        frappe.throw(_("Choose a valid platform."), frappe.ValidationError)

    default_type = frappe.db.get_single_value("HD Settings", "default_ticket_type")
    if not default_type:
        frappe.throw(_("Set the default ticket type in Helpdesk settings before accepting requests."))
    team = (frappe.local.conf or {}).get("pvnxt_support_agent_group")
    if not team or not frappe.db.exists("HD Team", team):
        frappe.throw(_("Configure pvnxt_support_agent_group with an existing HD Team, such as Central Support."))
    reference = _new_ticket_reference()
    ticket_data = {
        "doctype": "HD Ticket",
        "pvnxt_public_reference": reference,
        "subject": subject,
        "description": html.escape(description).replace("\n", "<br>"),
        "raised_by": email,
        "source": "Portal",
        "via_customer_portal": 1,
        "ticket_type": default_type,
        "agent_group": team or None,
        "pvnxt_portal": PORTALS[portal],
        "pvnxt_contact_name": name,
        "pvnxt_phone": _text(phone, 30),
        "pvnxt_category": CATEGORIES[category],
        "pvnxt_issue_type": ISSUE_TYPES[issue_type],
        "pvnxt_source_channel": {"web": "Web", "email": "Email", "whatsapp": "WhatsApp", "ai": "AI"}.get(_text(source_channel, 20).lower(), "Web"),
        "pvnxt_project_reference": _text(project_reference, 100),
        "pvnxt_source_page": _text(source_page, 300),
        "pvnxt_platform": PLATFORMS.get(platform, ""),
    }
    doc = frappe.get_doc(ticket_data)
    doc.insert(ignore_permissions=True)

    reference = _ticket_reference(doc)
    confirmation_sent = False
    try:
        frappe.sendmail(
            recipients=[email],
            subject="PVNXT support request received: " + reference,
            message=(
                "<p>Hello " + html.escape(name) + ",</p>"
                "<p>We have received your support request.</p>"
                "<p><b>Reference:</b> " + html.escape(reference) + "<br>"
                "<b>Portal:</b> " + html.escape(PORTALS[portal]) + "<br>"
                "<b>Subject:</b> " + html.escape(subject) + "</p>"
                "<p>To view updates or reply, open <a href='"
                + "https://help.pvnxt.com/requests.html"
                + "'>PVNXT Help – Track requests</a> and verify this email address.</p>"
                "<p>PVNXT Support</p>"
            ),
            reference_doctype="HD Ticket",
            reference_name=doc.name,
        )
        confirmation_sent = True
    except Exception:
        frappe.log_error(title="PVNXT ticket acknowledgement email failed", message=reference)

    return {"reference": reference, "created": True, "confirmation_sent": confirmation_sent}


@frappe.whitelist()
def request_access_code(email=None):
    _assert_gateway()
    email = _email(email)
    _rate_limit("otp-ip:" + _ip(), 20, 60)
    _rate_limit("otp-email:" + email, 3, OTP_RESEND_SECONDS)

    exists = frappe.db.exists("HD Ticket", {"raised_by": email})
    # Keep the response identical whether this email owns tickets or not.
    if exists:
        code = "{0:06d}".format(secrets.randbelow(1000000))
        data = {"digest": _code_digest(email, code), "attempts": 0, "expires_at": time.time() + OTP_TTL_SECONDS}
        _cache_set("pvnxt_support_otp:" + hashlib.sha256(email.encode("utf-8")).hexdigest(), data, OTP_TTL_SECONDS)
        try:
            frappe.sendmail(
                recipients=[email],
                subject="Your PVNXT support verification code",
                message=(
                    "<p>Use this code to view your PVNXT support requests:</p>"
                    "<p style='font-size:24px;font-weight:700;letter-spacing:4px'>"
                    + code
                    + "</p><p>This code expires in 10 minutes and can be used once. "
                    "If you did not request it, you can ignore this email.</p>"
                ),
            )
        except Exception:
            frappe.log_error(title="PVNXT ticket verification email failed", message=hashlib.sha256(email.encode("utf-8")).hexdigest())
    return {"sent": True, "message": "If requests exist for this address, a verification code has been sent."}


@frappe.whitelist()
def verify_access_code(email=None, code=None):
    _assert_gateway()
    email = _email(email)
    code = _text(code, 8)
    if not re.fullmatch(r"\d{6}", code):
        frappe.throw(_("Enter the six-digit verification code."), frappe.ValidationError)
    _rate_limit("otp-verify-ip:" + _ip(), 15, 60)

    key = "pvnxt_support_otp:" + hashlib.sha256(email.encode("utf-8")).hexdigest()
    record = _cache_get(key)
    if not record:
        frappe.throw(_("The code is invalid or has expired. Request a new code."), frappe.ValidationError)
    if float(record.get("expires_at") or 0) <= time.time():
        frappe.cache().delete_value(key)
        frappe.throw(_("The code is invalid or has expired. Request a new code."), frappe.ValidationError)
    record["attempts"] = int(record.get("attempts", 0)) + 1
    if not secrets.compare_digest(record.get("digest", ""), _code_digest(email, code)):
        if record["attempts"] >= MAX_OTP_ATTEMPTS:
            frappe.cache().delete_value(key)
            frappe.throw(_("Too many attempts. Request a new code."), frappe.ValidationError)
        remaining = max(1, int(float(record.get("expires_at") or 0) - time.time()))
        _cache_set(key, record, remaining)
        frappe.throw(_("The code is invalid or has expired."), frappe.ValidationError)
    frappe.cache().delete_value(key)

    session_token = secrets.token_urlsafe(32)
    _cache_set(
        "pvnxt_support_session:" + _token_digest(session_token),
        {"email": email, "created_at": str(now_datetime())},
        SESSION_TTL_SECONDS,
    )
    tickets = frappe.get_all(
        "HD Ticket",
        filters={"raised_by": email},
        fields=["pvnxt_public_reference", "subject", "status", "creation", "modified", "pvnxt_portal"],
        order_by="modified desc",
        limit_page_length=MAX_TICKETS_PER_EMAIL,
        ignore_permissions=True,
    )
    safe_tickets = []
    for row in tickets:
        safe_tickets.append({
            "reference": row.pvnxt_public_reference,
            "subject": row.subject,
            "portal": row.pvnxt_portal or "",
            "status": row.status or "Open",
            "updated_at": str(row.modified or row.creation or ""),
        })
    return {"guest_session": session_token, "tickets": safe_tickets}


@frappe.whitelist()
def list_my_tickets(guest_session=None):
    _assert_gateway()
    email = _guest_email(guest_session)
    _rate_limit("ticket-list:" + email, 60, 60)
    rows = frappe.get_all(
        "HD Ticket",
        filters={"raised_by": email},
        fields=["pvnxt_public_reference", "subject", "status", "creation", "modified", "pvnxt_portal"],
        order_by="modified desc",
        limit_page_length=MAX_TICKETS_PER_EMAIL,
        ignore_permissions=True,
    )
    return {
        "tickets": [
            {
                "reference": row.pvnxt_public_reference,
                "subject": row.subject,
                "portal": row.pvnxt_portal or "",
                "status": row.status or "Open",
                "updated_at": str(row.modified or row.creation or ""),
            }
            for row in rows
        ]
    }


@frappe.whitelist()
def get_ticket(guest_session=None, reference=None):
    _assert_gateway()
    email = _guest_email(guest_session)
    _rate_limit("ticket-detail:" + email, 60, 60)
    doc = _ticket_for_email(reference, email)
    communications = frappe.get_all(
        "Communication",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": doc.name,
            "communication_type": "Communication",
        },
        fields=["sender", "content", "creation", "sent_or_received"],
        order_by="creation asc",
        limit_page_length=200,
        ignore_permissions=True,
    )
    messages = []
    # The first customer message is stored on HD Ticket.description, not
    # necessarily as a Communication. Include it so a newly opened request
    # never looks like an empty conversation.
    initial_message = _plain_text(doc.description)
    communication_texts = {_plain_text(item.content) for item in communications}
    if initial_message and initial_message not in communication_texts:
        messages.append({
            "author": "You",
            "message": initial_message,
            "created_at": str(doc.creation or ""),
        })
    for item in communications:
        message_text = _plain_text(item.content)
        if not message_text:
            continue
        messages.append({
            "author": "Support" if item.sent_or_received == "Sent" else "You",
            "message": message_text,
            "created_at": str(item.creation or ""),
        })
    return {
        "ticket": {
            "reference": _ticket_reference(doc),
            "subject": doc.subject,
            "portal": doc.get("pvnxt_portal") or "",
            "status": doc.status or "Open",
            "created_at": str(doc.creation or ""),
            "messages": messages,
        }
    }


@frappe.whitelist()
def add_reply(guest_session=None, reference=None, message=None):
    _assert_gateway()
    email = _guest_email(guest_session)
    _rate_limit("ticket-reply:" + email, 10, 60)
    doc = _ticket_for_email(reference, email)
    message = _text(message, 4000)
    if not message:
        frappe.throw(_("Write a reply before sending."), frappe.ValidationError)
    if (doc.status or "").lower() == "closed":
        frappe.throw(_("This request is closed. Please raise a new request for further help."), frappe.ValidationError)

    previous_user = frappe.session.user
    try:
        # Helpdesk's customer-reply method uses the active session as the
        # Communication sender and applies its reopen/notification behaviour.
        frappe.session.user = email
        doc.create_communication_via_contact(
            html.escape(message).replace("\n", "<br>"),
            new_ticket=False,
        )
    finally:
        frappe.session.user = previous_user
    return {"added": True}


@frappe.whitelist()
def revoke_guest_session(guest_session=None):
    _assert_gateway()
    if guest_session:
        frappe.cache().delete_value("pvnxt_support_session:" + _token_digest(guest_session))
    return {"revoked": True}
