# -*- coding: utf-8 -*-
import json
import logging

import werkzeug

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


def _json_response(data, status=200):
    return werkzeug.wrappers.Response(
        json.dumps(data, default=str),
        status=status,
        content_type="application/json; charset=utf-8",
    )


def _error(message, status=400, code="bad_request"):
    _logger.warning("Telegram AI API error [%s]: %s", code, message)
    return _json_response({"success": False, "error": message, "error_code": code}, status=status)


def _get_json_body():
    """Parse the raw request body as JSON. Returns (dict_or_None, error_str_or_None)."""
    raw = request.httprequest.data
    if not raw:
        return {}, None
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None, "Request body must be a JSON object."
        return data, None
    except (ValueError, UnicodeDecodeError) as exc:
        return None, "Invalid JSON body: %s" % exc


def _lead_to_dict(lead):
    return {
        "lead_id": lead.id,
        "name": lead.name,
        "contact_name": lead.contact_name,
        "phone": lead.phone,
        "email": lead.email_from,
        "company": lead.partner_name,
        "x_telegram_chat_id": lead.x_telegram_chat_id,
        "x_telegram_username": lead.x_telegram_username,
        "x_product_interest": lead.x_product_interest,
        "x_customer_requirement": lead.x_customer_requirement,
        "x_customer_budget": lead.x_customer_budget,
        "x_required_timeline": lead.x_required_timeline,
        "x_customer_location": lead.x_customer_location,
        "x_preferred_contact_time": lead.x_preferred_contact_time,
        "x_ai_lead_score": lead.x_ai_lead_score,
        "x_ai_summary": lead.x_ai_summary,
        "x_handoff_reason": lead.x_handoff_reason,
        "stage_id": lead.stage_id.name if lead.stage_id else None,
        "user_id": lead.user_id.id if lead.user_id else None,
        "salesperson": lead.user_id.name if lead.user_id else None,
    }


class TelegramCrmController(http.Controller):

    # -------------------------------------------------------------
    # Auth helper
    # -------------------------------------------------------------
    def _authorized(self):
        configured_key = (
            request.env["ir.config_parameter"]
            .sudo()
            .get_param("telegram_crm_connector.api_key")
        )
        if not configured_key:
            # Safe default: nothing works until an admin sets a key.
            return False
        sent_key = request.httprequest.headers.get("X-Api-Key")
        return bool(sent_key) and sent_key == configured_key

    # Health check
    @http.route(
        "/telegram_crm/api/ping", type="http", auth="public",
        methods=["GET", "POST"], csrf=False,
    )
    def ping(self, **kwargs):
        if not self._authorized():
            return _error("Invalid or missing API key.", status=401, code="unauthorized")
        return _json_response({"success": True, "status": "ok", "odoo_module": "telegram_crm_connector"})

    # 1) Search lead by Telegram chat id (falls back to phone/username)
    @http.route(
        "/telegram_crm/api/lead/search", type="http", auth="public",
        methods=["POST"], csrf=False,
    )
    def lead_search(self, **kwargs):
        if not self._authorized():
            return _error("Invalid or missing API key.", status=401, code="unauthorized")

        payload, err = _get_json_body()
        if err:
            return _error(err, status=400, code="invalid_json")

        chat_id = payload.get("chat_id")
        if not chat_id:
            return _error("'chat_id' is required.", status=422, code="missing_field")

        try:
            lead = request.env["crm.lead"].sudo().telegram_find_lead(
                chat_id, phone=payload.get("phone")
            )
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Telegram AI: search failed")
            return _error("Internal error while searching lead: %s" % exc, status=500, code="internal_error")

        if not lead:
            return _json_response({"success": True, "found": False, "lead_id": None, "lead": None})
        return _json_response({"success": True, "found": True, "lead": _lead_to_dict(lead)})

    # 2) Create a new lead
    @http.route(
        "/telegram_crm/api/lead/create", type="http", auth="public",
        methods=["POST"], csrf=False,
    )
    def lead_create(self, **kwargs):
        if not self._authorized():
            return _error(
                "Invalid or missing API key.",
                status=401,
                code="unauthorized"
            )

        payload, err = _get_json_body()
        if err:
            return _error(err, status=400, code="invalid_json")

        # Support both formats:
        # 1. Flat JSON
        # 2. Nested JSON (lead object)
        lead_payload = payload.get("lead", payload)

        # Copy top-level fields if they are missing inside lead
        if payload.get("chat_id"):
            lead_payload["chat_id"] = payload.get("chat_id")

        if payload.get("lead_score") is not None:
            lead_payload["lead_score"] = payload.get("lead_score")

        if payload.get("reply") and not lead_payload.get("notes"):
            lead_payload["notes"] = payload.get("reply")

        if payload.get("human_handoff"):
            lead_payload["handoff_reason"] = payload.get("handoff_reason", "")

        if not lead_payload.get("chat_id"):
            return _error(
                "'chat_id' is required.",
                status=422,
                code="missing_field"
            )

        try:
            lead = (
                request.env["crm.lead"]
                .sudo()
                .telegram_create_lead(lead_payload)
            )
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Telegram AI: create failed")
            return _error(
                "Internal error while creating lead: %s" % exc,
                status=500,
                code="internal_error"
            )

        return _json_response(
            {
                "success": True,
                "created": True,
                "lead": _lead_to_dict(lead),
            },
            status=201,
        )

    
    # 3) Update an existing lead (merge, never blanks collected data)
    @http.route(
        "/telegram_crm/api/lead/update", type="http", auth="public",
        methods=["POST"], csrf=False,
    )
    
    def lead_update(self, **kwargs):
        if not self._authorized():
            return _error("Invalid or missing API key.", status=401, code="unauthorized")

        payload, err = _get_json_body()
        if err:
            return _error(err, status=400, code="invalid_json")

        lead_id = payload.get("lead_id")
        if not lead_id:
            return _error("'lead_id' is required.", status=422, code="missing_field")

        lead = request.env["crm.lead"].sudo().browse(int(lead_id))
        if not lead.exists():
            return _error("No lead found with id %s" % lead_id, status=404, code="not_found")

        try:
            lead.telegram_update_lead(payload)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Telegram AI: update failed")
            return _error("Internal error while updating lead: %s" % exc, status=500, code="internal_error")

        return _json_response({"success": True, "updated": True, "lead": _lead_to_dict(lead)})

    # 4) Upsert (search + create/update in one call)
    
    @http.route(
        "/telegram_crm/api/lead/upsert", type="http", auth="public",
        methods=["POST"], csrf=False,
    )
    def lead_upsert(self, **kwargs):
        if not self._authorized():
            return _error("Invalid or missing API key.", status=401, code="unauthorized")

        payload, err = _get_json_body()
        if err:
            return _error(err, status=400, code="invalid_json")

        if not payload.get("chat_id"):
            return _error("'chat_id' is required.", status=422, code="missing_field")

        try:
            lead, created = request.env["crm.lead"].sudo().telegram_upsert_lead(payload)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Telegram AI: upsert failed")
            return _error("Internal error while upserting lead: %s" % exc, status=500, code="internal_error")

        return _json_response(
            {"success": True, "created": created, "updated": not created, "lead": _lead_to_dict(lead)},
            status=201 if created else 200,
        )

    # 5) Create a follow-up activity for the salesperson
    
    @http.route(
        "/telegram_crm/api/activity/create", type="http", auth="public",
        methods=["POST"], csrf=False,
    )
    def activity_create(self, **kwargs):
        if not self._authorized():
            return _error("Invalid or missing API key.", status=401, code="unauthorized")

        payload, err = _get_json_body()
        if err:
            return _error(err, status=400, code="invalid_json")

        lead_id = payload.get("lead_id")
        if not lead_id:
            return _error("'lead_id' is required.", status=422, code="missing_field")

        lead = request.env["crm.lead"].sudo().browse(int(lead_id))
        if not lead.exists():
            return _error("No lead found with id %s" % lead_id, status=404, code="not_found")

        try:
            activity = lead.telegram_schedule_activity(
                note=payload.get("note"),
                summary=payload.get("summary"),
                user_id=payload.get("user_id"),
            )
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Telegram AI: activity create failed")
            return _error("Internal error while creating activity: %s" % exc, status=500, code="internal_error")

        return _json_response({"success": True, "activity_id": activity.id, "lead_id": lead.id}, status=201)
