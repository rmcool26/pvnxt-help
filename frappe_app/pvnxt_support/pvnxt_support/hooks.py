app_name = "pvnxt_support"
app_title = "PVNXT Support"
app_publisher = "Terranxt"
app_description = "Guest ticketing integration for PVNXT Help"
app_email = "support@terranxt.com"
app_license = "MIT"

required_apps = ["helpdesk"]

after_install = "pvnxt_support.install.after_install"
after_migrate = "pvnxt_support.install.after_migrate"

# PVNXT brand treatment for the Frappe desk/agent interface.
app_include_css = "/assets/pvnxt_support/css/pvnxt_desk.css"

# Generate public references for tickets arriving through email and other native channels.
doc_events = {
    "HD Ticket": {
        "before_insert": "pvnxt_support.events.before_ticket_insert",
    },
    "WA Message": {
        "after_insert": "pvnxt_support.whatsapp_bridge.on_message_insert",
    },
}

doctype_js = {"HD Ticket": "public/js/hd_ticket.js"}
