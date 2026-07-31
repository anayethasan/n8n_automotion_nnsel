{
    'name': "Telegram AI Lead Connector",

    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'REST API bridge between the n8n + Ollama Telegram AI workflow and Odoo CRM leads',
    'description': """
    Telegram AI Lead Connector
    ===========================
    This module exposes a small, API-key protected REST layer on top of
    ``crm.lead`` so that an external n8n workflow (Telegram Bot API -> n8n ->
    Ollama local AI -> this module) can:

    * Search for an existing lead by Telegram chat id (or phone, if shared).
    * Create a new CRM lead from the AI-collected information.
    * Update an existing lead without erasing previously collected data.
    * Upsert (search + create/update) in a single call.
    * Create a follow-up activity for the assigned salesperson.

    It also adds the Telegram-specific fields required by the automation
    specification (x_telegram_chat_id, x_telegram_username, x_ai_lead_score,
    x_ai_summary, ...) and a place in Settings to configure the shared API key
    used to authenticate requests coming from n8n.

    This is the Telegram edition of the connector: the client could not get
    WhatsApp Cloud API access approved in time, so per their instruction the
    messaging channel was switched to Telegram (via a Telegram Bot, free and
    self-hosted end to end). Every other part of the original automation
    brief (n8n, Ollama, Odoo Community, PostgreSQL, lead scoring, human
    handover, duplicate protection, etc.) stays exactly the same.

    No third-party paid service is required. All endpoints are plain JSON over
    HTTP (not the Odoo JSON-RPC envelope), so they can be called directly from
    an n8n "HTTP Request" node.
    """,

    'author': "Anayet Hasan Niloy",
    'website': "https://anayet-hasan-niloy.vercel.app",

    # Categories can be used to filter modules in modules listing
    # Check https://github.com/odoo/odoo/blob/15.0/odoo/addons/base/data/ir_module_category_data.xml
    # for the full list
    'category': 'Technology',
    'version': '0.1',

    # any module necessary for this one to work correctly
    'depends': ['crm', 'mail', 'utm'],

    # always loaded
    'data': [
        # 'security/ir.model.access.csv',
        'views/crm_lead_views.xml',
    ],
    # only loaded in demonstration mode
    'demo': [
        'demo/demo.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

