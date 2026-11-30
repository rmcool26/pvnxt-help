import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def _ensure_gateway_role():
    role_name = "PVNXT Support Gateway"
    if not frappe.db.exists("Role", role_name):
        frappe.get_doc(
            {
                "doctype": "Role",
                "role_name": role_name,
                "desk_access": 0,
            }
        ).insert(ignore_permissions=True)


def _ensure_ticket_fields():
    fields = {
        "HD Ticket": [
            {
                "fieldname": "pvnxt_public_reference",
                "label": "PVNXT Public Reference",
                "fieldtype": "Data",
                "insert_after": "subject",
                "unique": 1,
                "read_only": 1,
                "in_list_view": 1,
                "in_standard_filter": 1,
                "description": "Random customer-facing reference. Do not use the internal ticket ID externally.",
            },
            {
                "fieldname": "pvnxt_portal",
                "label": "PVNXT Portal",
                "fieldtype": "Select",
                "options": "Studio\nGo\nConnect\nSCADA\nAtlas\nArtha\nAccount & Security",
                "insert_after": "ticket_type",
                "in_list_view": 1,
                "in_standard_filter": 1,
                "description": "PVNXT product portal associated with this request.",
            },
            {
                "fieldname": "pvnxt_category",
                "label": "PVNXT Category",
                "fieldtype": "Select",
                "options": "Login and access\nAccount\nProject\nTechnical issue\nPayment and billing\nInstallation\nPlant monitoring\nFeature request\nOther",
                "insert_after": "pvnxt_portal",
                "in_list_view": 1,
                "in_standard_filter": 1,
            },
            {
                "fieldname": "pvnxt_contact_name",
                "label": "PVNXT Contact Name",
                "fieldtype": "Data",
                "insert_after": "pvnxt_category",
            },
            {
                "fieldname": "pvnxt_phone",
                "label": "PVNXT Contact Phone",
                "fieldtype": "Data",
                "insert_after": "pvnxt_contact_name",
            },
            {
                "fieldname": "pvnxt_issue_type",
                "label": "PVNXT Issue Type",
                "fieldtype": "Select",
                "options": "Question\nBug\nIncident\nRequest",
                "insert_after": "pvnxt_phone",
                "in_standard_filter": 1,
            },
            {
                "fieldname": "pvnxt_source_channel",
                "label": "PVNXT Source Channel",
                "fieldtype": "Select",
                "options": "Web\nEmail\nWhatsApp\nAI",
                "default": "Email",
                "insert_after": "pvnxt_issue_type",
                "in_list_view": 1,
                "in_standard_filter": 1,
                "read_only": 1,
            },
            {
                "fieldname": "pvnxt_project_reference",
                "label": "PVNXT Project Reference",
                "fieldtype": "Data",
                "insert_after": "pvnxt_source_channel",
                "in_standard_filter": 1,
            },
            {
                "fieldname": "pvnxt_source_page",
                "label": "PVNXT Source Page",
                "fieldtype": "Data",
                "insert_after": "pvnxt_project_reference",
            },
            {
                "fieldname": "pvnxt_platform",
                "label": "PVNXT Platform",
                "fieldtype": "Select",
                "options": "\nWeb browser\nAndroid\niOS\nNot sure",
                "insert_after": "pvnxt_source_page",
            },
        ]
    }
    if frappe.db.exists("DocType", "WA Profile"):
        fields["HD Ticket"].append(
            {
                "fieldname": "pvnxt_whatsapp_profile",
                "label": "PVNXT WhatsApp Profile",
                "fieldtype": "Link",
                "options": "WA Profile",
                "insert_after": "pvnxt_phone",
                "in_standard_filter": 1,
                "description": "WhatsApp contact profile linked to this request.",
            }
        )
    create_custom_fields(fields, update=True)


def after_install():
    _ensure_gateway_role()
    _ensure_ticket_fields()


def _backfill_existing_tickets():
    from pvnxt_support.api.guest import _new_ticket_reference

    while True:
        rows = frappe.db.sql(
            """
            SELECT name, source
            FROM `tabHD Ticket`
            WHERE IFNULL(pvnxt_public_reference, '') = ''
            LIMIT 500
            """,
            as_dict=True,
        )
        if not rows:
            break
        for row in rows:
            frappe.db.set_value(
                "HD Ticket",
                row.name,
                {
                    "pvnxt_public_reference": _new_ticket_reference(),
                    "pvnxt_source_channel": "Email" if row.source == "Email" else "Web",
                },
                update_modified=False,
            )


def after_migrate():
    _ensure_gateway_role()
    _ensure_ticket_fields()
    _backfill_existing_tickets()
