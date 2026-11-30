"""Helpdesk document events for PVNXT ticket metadata."""
from pvnxt_support.api.guest import _new_ticket_reference


def before_ticket_insert(doc, method=None):
    if not doc.get("pvnxt_public_reference"):
        doc.pvnxt_public_reference = _new_ticket_reference()
    if doc.get("pvnxt_whatsapp_profile"):
        doc.pvnxt_source_channel = "WhatsApp"
    else:
        channel = doc.get("pvnxt_source_channel")
        if not channel or (doc.get("source") == "Portal" and channel == "Email"):
            doc.pvnxt_source_channel = "Web" if doc.get("source") == "Portal" else "Email"
