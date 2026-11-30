"""Helpdesk document events for PVNXT ticket metadata."""
from pvnxt_support.api.guest import _new_ticket_reference


def before_ticket_insert(doc, method=None):
    if not doc.get("pvnxt_public_reference"):
        doc.pvnxt_public_reference = _new_ticket_reference()
    if not doc.get("pvnxt_source_channel"):
        doc.pvnxt_source_channel = "Email" if doc.get("source") == "Email" else "Web"
