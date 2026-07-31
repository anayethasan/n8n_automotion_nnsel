# -*- coding: utf-8 -*-
import logging
 
from odoo import api, fields, models
 
_logger = logging.getLogger(__name__)
 
TELEGRAM_SOURCE_NAME = "Telegram AI Assistant"
 
# Text-like fields where an update should NEVER erase previously collected
# information with a blank value. Only overwrite when the new value is
# non-empty. This implements spec rule:
# "Update the same lead when the customer provides more information."
MERGE_ONLY_IF_NOT_EMPTY = [
    "x_product_interest",
    "x_customer_requirement",
    "x_customer_budget",
    "x_required_timeline",
    "x_customer_location",
    "x_preferred_contact_time",
    "x_ai_summary",
    "x_handoff_reason",
    "contact_name",
    "email_from",
    "partner_name",
    "phone",
    "x_mobile",
    "x_telegram_username",
]
 
# Fields that are always safe to overwrite with the latest value
# (they represent "current state", not "collected facts").
ALWAYS_OVERWRITE = [
    "x_telegram_message_id",
    "x_ai_lead_score",
    "x_last_message_time",
]
 
 
class CrmLead(models.Model):
    _inherit = "crm.lead"
 
    x_mobile = fields.Char(string="WhatsApp/Telegram Mobile")
 
    # --- Telegram / AI custom fields (per automation spec section 10) ----
    x_telegram_chat_id = fields.Char(
        string="Telegram Chat ID", index=True,
        help="Numeric Telegram chat id (message.chat.id from the Telegram "
             "Bot API). This is the identifier used to send replies back "
             "to the customer, so it is the primary lookup key instead of "
             "a phone number.",
    )
    x_telegram_username = fields.Char(
        string="Telegram Username",
        help="Customer's Telegram @username, when available (optional, "
             "Telegram users are not required to set one).",
    )
    x_telegram_message_id = fields.Char(
        string="Last Telegram Message ID",
        help="Telegram message_id of the most recent inbound message.",
    )
    x_product_interest = fields.Char(string="Product/Service Interest")
    x_customer_requirement = fields.Text(string="Customer Requirement")
    x_customer_budget = fields.Char(string="Approximate Budget")
    x_required_timeline = fields.Char(string="Required Timeline")
    x_customer_location = fields.Char(string="Customer Location")
    x_preferred_contact_time = fields.Char(string="Preferred Contact Time")
    x_ai_lead_score = fields.Integer(string="AI Lead Score", default=0)
    x_ai_summary = fields.Text(string="AI Conversation Summary")
    x_handoff_reason = fields.Char(string="Human Handoff Reason")
    x_last_message_time = fields.Datetime(string="Last Telegram Message Time")
 
    # -----------------------------------------------------------------
    # Lookup helpers
    # -----------------------------------------------------------------
    @api.model
    def telegram_find_lead(self, chat_id, phone=None):
        """Search by Telegram chat id first (this is the reliable, always
        present identifier), then fall back to phone/mobile if the
        customer shared their contact and a chat_id match was not found.
        Returns a single recordset (or empty).
        """
        if not chat_id:
            return self.browse()
 
        domain = [("x_telegram_chat_id", "=", str(chat_id)), ("active", "=", True)]
        lead = self.search(domain, order="create_date desc", limit=1)
        if lead:
            return lead
 
        # Fallback: some leads might exist from other channels using the
        # standard "phone" field, or our custom "x_mobile" field, but
        # without x_telegram_chat_id set yet. Note: crm.lead has no native
        # "mobile" field, so we search x_mobile instead.
        if phone:
            domain = [
                        "&",
                            ("active", "=", True),
                            "|",
                                ("phone", "=", phone),
                                ("x_mobile", "=", phone),
                    ]
            lead = self.search(domain, order="create_date desc", limit=1)
            return lead
 
        return self.browse()
 
    # -----------------------------------------------------------------
    # Create / Update from the AI JSON payload
    # -----------------------------------------------------------------
    @api.model
    def _get_telegram_source(self):
        source = self.env["utm.source"].search(
            [("name", "=", TELEGRAM_SOURCE_NAME)], limit=1
        )
        if not source:
            source = self.env["utm.source"].create({"name": TELEGRAM_SOURCE_NAME})
        return source
 
    @api.model
    def _build_description(self, vals):
        parts = ["Source: Telegram AI Assistant"]
        if vals.get("x_customer_requirement"):
            parts.append("Customer requirement:\n%s" % vals["x_customer_requirement"])
        if vals.get("x_customer_budget"):
            parts.append("Budget:\n%s" % vals["x_customer_budget"])
        if vals.get("x_required_timeline"):
            parts.append("Timeline:\n%s" % vals["x_required_timeline"])
        if vals.get("x_customer_location"):
            parts.append("Location:\n%s" % vals["x_customer_location"])
        if vals.get("x_ai_lead_score") is not None:
            parts.append("AI lead score:\n%s" % vals["x_ai_lead_score"])
        if vals.get("x_ai_summary"):
            parts.append("Conversation summary:\n%s" % vals["x_ai_summary"])
        return "\n\n".join(parts)
 
    @api.model
    def telegram_create_lead(self, payload):
        """Create a new crm.lead from a normalized AI payload dict.
        `payload` keys follow the Telegram AI JSON contract (see README).
        """
        name = payload.get("name") or "Unknown"
        product = payload.get("product_interest") or "General Inquiry"
 
        vals = {
            "type": "lead",
            "name": "Telegram Lead - %s - %s" % (name, product),
            "contact_name": name,
            "phone": payload.get("phone") or False,
            "x_mobile": payload.get("phone") or False,
            "email_from": payload.get("email") or False,
            "partner_name": payload.get("company") or False,
            "source_id": self._get_telegram_source().id,
            "x_telegram_chat_id": str(payload.get("chat_id")) if payload.get("chat_id") else False,
            "x_telegram_username": payload.get("username") or False,
            "x_telegram_message_id": payload.get("telegram_message_id"),
            "x_product_interest": payload.get("product_interest"),
            "x_customer_requirement": payload.get("requirement"),
            "x_customer_budget": payload.get("budget"),
            "x_required_timeline": payload.get("timeline"),
            "x_customer_location": payload.get("location"),
            "x_preferred_contact_time": payload.get("preferred_contact_time"),
            "x_ai_lead_score": payload.get("lead_score") or 0,
            "x_ai_summary": payload.get("notes") or payload.get("summary"),
            "x_last_message_time": fields.Datetime.now(),
        }
        if payload.get("priority") is not None:
            vals["priority"] = str(payload["priority"])
        if payload.get("team_id"):
            vals["team_id"] = payload["team_id"]
        if payload.get("user_id"):
            vals["user_id"] = payload["user_id"]
 
        vals["description"] = self._build_description(vals)
        vals = {k: v for k, v in vals.items() if v is not False or k == "description"}
 
        lead = self.create(vals)
        _logger.info("Telegram AI: created crm.lead %s for chat_id %s", lead.id, payload.get("chat_id"))
        return lead
 
    def telegram_update_lead(self, payload):
        """Update `self` (a single crm.lead recordset) with new AI payload
        data, never blanking out previously collected fields with empty
        values coming from a follow-up message.
        """
        self.ensure_one()
        candidate_vals = {
            "contact_name": payload.get("name"),
            "phone": payload.get("phone"),
            "x_mobile": payload.get("phone"),
            "email_from": payload.get("email"),
            "partner_name": payload.get("company"),
            "x_telegram_chat_id": str(payload["chat_id"]) if payload.get("chat_id") else None,
            "x_telegram_username": payload.get("username"),
            "x_telegram_message_id": payload.get("telegram_message_id"),
            "x_product_interest": payload.get("product_interest"),
            "x_customer_requirement": payload.get("requirement"),
            "x_customer_budget": payload.get("budget"),
            "x_required_timeline": payload.get("timeline"),
            "x_customer_location": payload.get("location"),
            "x_preferred_contact_time": payload.get("preferred_contact_time"),
            "x_ai_lead_score": payload.get("lead_score"),
            "x_ai_summary": payload.get("notes") or payload.get("summary"),
            "x_last_message_time": fields.Datetime.now(),
        }
 
        vals = {}
        for field_name, new_value in candidate_vals.items():
            if field_name in ALWAYS_OVERWRITE or field_name not in MERGE_ONLY_IF_NOT_EMPTY:
                if new_value not in (None, False):
                    vals[field_name] = new_value
            else:
                if new_value:
                    vals[field_name] = new_value
 
        if vals:
            vals["description"] = self._build_description({**self._read_current(), **vals})
            self.write(vals)
        _logger.info("Telegram AI: updated crm.lead %s", self.id)
        return self
 
    def _read_current(self):
        self.ensure_one()
        return {
            "x_customer_requirement": self.x_customer_requirement,
            "x_customer_budget": self.x_customer_budget,
            "x_required_timeline": self.x_required_timeline,
            "x_customer_location": self.x_customer_location,
            "x_ai_lead_score": self.x_ai_lead_score,
            "x_ai_summary": self.x_ai_summary,
        }
 
    @api.model
    def telegram_upsert_lead(self, payload):
        """Search then create-or-update in a single call. Returns
        (lead, created_bool).
        """
        chat_id = payload.get("chat_id")
        lead = self.telegram_find_lead(chat_id, phone=payload.get("phone")) if chat_id else self.browse()
        if lead:
            lead.telegram_update_lead(payload)
            return lead, False
        lead = self.telegram_create_lead(payload)
        return lead, True
 
    def telegram_schedule_activity(self, note=None, summary=None, user_id=None):
        """Create a follow-up "To Do" activity for the salesperson."""
        self.ensure_one()
        activity_vals = dict(
            summary=summary or "Follow up on Telegram lead",
            note=note or "",
        )
        if user_id:
            activity_vals["user_id"] = user_id
        activity = self.activity_schedule(
            "mail.mail_activity_data_todo", **activity_vals
        )
        _logger.info("Telegram AI: activity %s created for lead %s", activity.id, self.id)
        return activity