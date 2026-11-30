frappe.ui.form.on("HD Ticket", {
  refresh(frm) {
    if (frm.is_new() || frm.doc.pvnxt_source_channel !== "WhatsApp" || !frm.doc.pvnxt_whatsapp_profile) {
      return;
    }

    frm.add_custom_button(__("Reply on WhatsApp"), () => {
      const dialog = new frappe.ui.Dialog({
        title: __("Reply on WhatsApp"),
        fields: [
          {
            fieldname: "message",
            label: __("Message"),
            fieldtype: "Small Text",
            reqd: 1,
            description: __("The reply is sent from the connected PVNXT WhatsApp Business number.")
          }
        ],
        primary_action_label: __("Send reply"),
        primary_action(values) {
          const button = dialog.get_primary_btn();
          button.prop("disabled", true);
          frappe.call({
            method: "pvnxt_support.whatsapp_bridge.send_reply",
            args: { ticket: frm.doc.name, message: values.message },
            freeze: true,
            freeze_message: __("Sending WhatsApp reply…")
          }).then(() => {
            dialog.hide();
            frappe.show_alert({ message: __("WhatsApp reply sent"), indicator: "green" });
            frm.reload_doc();
          }).catch(() => button.prop("disabled", false));
        }
      });
      dialog.show();
    }, __("Reply"));
  }
});
