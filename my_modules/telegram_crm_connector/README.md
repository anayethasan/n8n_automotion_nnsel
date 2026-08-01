# Telegram AI Lead Connector — Odoo 19 Community module

This is the **Telegram edition** of the Odoo-side connector for the
WhatsApp/Telegram + n8n + Ollama automation brief. Only the messaging
channel changed (WhatsApp Cloud API → Telegram Bot API, because WhatsApp
Cloud API access could not be arranged in time); every other part of the
brief — n8n, Ollama, Odoo Community, PostgreSQL, lead scoring, human
handover, duplicate protection — stays exactly the same.

This module does **not** talk to Telegram or Ollama directly — that is
n8n's job. It only exposes a small, API-key protected REST layer on top
of `crm.lead` so your n8n workflow can search / create / update leads and
schedule follow-up activities, matching nodes 14–18 of the workflow spec
(brief section 11), with Telegram identifiers instead of WhatsApp ones.

No paid Odoo Enterprise feature is used — only `crm`, `mail` (both part of
Community Edition) and `utm` (also Community).

---

## 1. Why `chat_id` instead of `phone`

On WhatsApp, the phone number *is* the address you send replies to. On
Telegram, replies are sent to a numeric **chat id** (`message.chat.id`
from the Telegram Bot API webhook payload) — a phone number is usually
**not** available unless the customer explicitly shares their contact
card via a "Share phone number" button.

So in this module:
- **`x_telegram_chat_id`** is the primary, always-present identifier used
  for lead lookup (equivalent to `x_whatsapp_number` in the WhatsApp
  version).
- **`x_telegram_username`** stores the customer's `@username` when Telegram
  provides one (optional — many users don't set one).
- **`phone`** (the standard Odoo field) is only filled in if/when the
  customer shares their contact, and is used as a lookup fallback.

---

## 2. File structure

```
telegram_crm_connector/
├── __init__.py
├── __manifest__.py
├── README.md                          <- this file
├── controllers/
│   ├── __init__.py
│   └── main.py                        <- all REST endpoints (/telegram_crm/api/...)
├── models/
│   ├── __init__.py
│   └── crm_lead.py                    <- custom fields + search/create/update/activity logic
└── views/
    └── crm_lead_views.xml             <- adds a "Telegram AI" tab to the lead form + list columns
```

Same design rationale as the WhatsApp version: business logic lives on
`crm.lead` itself (reusable from the UI, `odoo shell`, or future
integrations), the controller stays thin (auth + JSON parsing only), and
no new model/`ir.model.access.csv` is needed because we only extend
`crm.lead` and every request runs under `sudo()` after the API key check.

---

## 3. Installation

1. Copy the `telegram_crm_connector` folder into your Odoo 19 custom
   addons path, e.g.:
   ```
   /odoo/custom-addons/telegram_crm_connector
   ```
   (If you had the old `whatsapp_crm_connector` folder installed, you can
   uninstall it first from Apps, or simply install this one alongside it
   — they use different field names and different URL prefixes, so they
   will not conflict.)
2. Restart the Odoo service so it picks up the new addons path folder.
3. In Odoo: **Apps → Update Apps List** (enable developer mode first if
   the button is hidden: Settings → General Settings → scroll down →
   Activate the developer mode).
4. Search for **"Telegram AI Lead Connector"** and click **Activate**.
5. Confirm the `crm.lead` form now has a new **"Telegram AI"** notebook
   tab (open any lead in CRM to check).

## 4. Configure the API key (required — the API refuses everything until this is set)

The endpoints are protected by a shared secret key that n8n must send in
an `X-Api-Key` header. By default no key is configured, and **every
request is rejected with 401** until you set one.

1. Enable developer mode (see above).
2. Go to **Settings → Technical → Parameters → System Parameters**.
3. Click **New** and create:
   - **Key**: `telegram_crm_connector.api_key`
   - **Value**: a long random string, e.g. generate one with
     `openssl rand -hex 32` on your PC.
4. Save. Use this same value later in your n8n "HTTP Request" nodes as
   the `X-Api-Key` header.

Keep this value only inside n8n Credentials (not hard-coded inside the
workflow JSON export) and never put it in screenshots or documentation,
per the brief's security section.

---

## 5. REST API reference

All endpoints:
- Are served at `http://<odoo-host>:8069/telegram_crm/api/...`
- Require header `X-Api-Key: <your key>` — missing/wrong key → `401`
- Accept/return `application/json`
- Return `{"success": true, ...}` on success, or
  `{"success": false, "error": "...", "error_code": "..."}` on failure,
  with an appropriate HTTP status code (400/401/404/422/500) so n8n's
  "IF" nodes can branch on the HTTP status or on `success`.

Odoo should only be reachable from inside your Docker network (it must
**not** be exposed through the Cloudflare tunnel — only the n8n webhook
should be public), e.g. `http://odoo:8069/telegram_crm/api/...` from the
n8n container.

### 5.1 `GET/POST /telegram_crm/api/ping`
Health check. Response: `{"success": true, "status": "ok", ...}`

### 5.2 `POST /telegram_crm/api/lead/search`
Maps to workflow node **"14. HTTP Request/Code – Search Odoo lead"**.

Request:
```json
{ "chat_id": "123456789", "phone": "" }
```
`phone` is optional and only used as a fallback if no lead is found by
`chat_id`.

Response (found):
```json
{ "success": true, "found": true, "lead": { "lead_id": 42, "x_telegram_chat_id": "123456789", "...": "..." } }
```
Response (not found):
```json
{ "success": true, "found": false, "lead_id": null, "lead": null }
```
Use this result to drive workflow node **"15. IF – Existing lead found"**.

### 5.3 `POST /telegram_crm/api/lead/create`
Maps to node **"17. HTTP Request/Code – Create Odoo lead"**. Use only
when 5.2 returned `found: false`.

Request body — matches the `lead` object from the Ollama JSON contract
(brief section 7), with Telegram identifiers instead of WhatsApp ones:
```json
{
  "chat_id": "123456789",
  "username": "rahim_traders",
  "name": "Rahim",
  "phone": "",
  "email": "",
  "company": "ABC Traders",
  "product_interest": "Odoo ERP",
  "requirement": "Sales, inventory and accounting",
  "budget": "",
  "timeline": "",
  "location": "Dhaka",
  "preferred_contact_time": "",
  "notes": "",
  "lead_score": 40,
  "telegram_message_id": "1834",
  "team_id": false,
  "user_id": false,
  "priority": "1"
}
```
Response: `{"success": true, "created": true, "lead": {...}}` (HTTP 201)

### 5.4 `POST /telegram_crm/api/lead/update`
Maps to node **"16. HTTP Request/Code – Update Odoo lead"**. Use only
when 5.2 returned `found: true`.

Request body: same fields as 5.3, **plus required `lead_id`**:
```json
{ "lead_id": 42, "chat_id": "123456789", "budget": "50,000 BDT", "timeline": "2 months" }
```
**Merge behaviour (important):** text fields such as `requirement`,
`budget`, `timeline`, `location`, `preferred_contact_time`, `notes`,
`name`, `email`, `company`, `phone`, `username` are **only overwritten if
the new value is non-empty**. This directly implements the brief's rule
*"Update the same lead when the customer provides more information"* — a
later message with a blank budget will never erase a budget collected
earlier. `lead_score`, `telegram_message_id` and the last-message
timestamp are always refreshed to the latest value.

Response: `{"success": true, "updated": true, "lead": {...}}`

### 5.5 `POST /telegram_crm/api/lead/upsert` (convenience, optional)
Combines 5.2 + 5.3/5.4 in a single call — use this if you'd rather build
a **simpler n8n workflow** with fewer HTTP Request nodes than the
brief's 20-node reference structure. Same body as 5.3, `chat_id` required.

Response: `{"success": true, "created": true|false, "updated": true|false, "lead": {...}}`

### 5.6 `POST /telegram_crm/api/activity/create`
Maps to node **"18. Odoo action – Create salesperson follow-up
activity"**. Call after 5.3/5.4/5.5 succeed, or whenever
`human_handoff: true` comes back from Ollama.

Request:
```json
{
  "lead_id": 42,
  "summary": "Telegram handoff: customer requested a quotation",
  "note": "Full AI conversation summary here...",
  "user_id": false
}
```
Response: `{"success": true, "activity_id": 7, "lead_id": 42}` (HTTP 201)

---

## 6. Field mapping (Ollama JSON → Odoo)

| Ollama `lead.*` JSON key   | Odoo `crm.lead` field         |
|----------------------------|--------------------------------|
| `chat_id`                  | `x_telegram_chat_id`           |
| `username`                 | `x_telegram_username`          |
| `name`                     | `contact_name`                 |
| `phone` (if shared)        | `phone`                        |
| `email`                    | `email_from`                   |
| `company`                  | `partner_name`                 |
| `product_interest`         | `x_product_interest`           |
| `requirement`               | `x_customer_requirement`       |
| `budget`                    | `x_customer_budget`            |
| `timeline`                  | `x_required_timeline`          |
| `location`                  | `x_customer_location`          |
| `preferred_contact_time`    | `x_preferred_contact_time`     |
| `notes`                     | `x_ai_summary`                 |
| `lead_score` (top-level)    | `x_ai_lead_score`              |
| `telegram_message_id`       | `x_telegram_message_id`        |
| n/a (set by n8n)            | `x_last_message_time`          |
| n/a (handoff_reason)        | `x_handoff_reason`             |

`source_id` is automatically set/looked-up as a `utm.source` named
**"Telegram AI Assistant"** on every new lead, and `type` is set to
`"lead"`.

---

## 7. Error handling (matches brief section 7)

Every endpoint wraps its logic in try/except and returns:
- `400` — malformed JSON body
- `401` — missing/invalid `X-Api-Key`
- `404` — `lead_id` not found (update/activity)
- `422` — a required field is missing (e.g. `chat_id`, `lead_id`)
- `500` — unexpected internal error (also logged via Odoo's standard
  logger with `_logger.exception`, visible in the Odoo log file /
  `docker logs odoo`)

Your n8n "Code – Parse and validate AI JSON" node should still do its own
retry-once-then-fallback logic on the **Ollama** response before ever
calling this API — this module only guards the **Odoo side** and will
never create a lead from a malformed request; it just returns an error
for n8n to catch and log.

---

## 8. Quick test with curl

```bash
API_KEY="paste-your-key-here"

curl -s -X POST http://localhost:8069/telegram_crm/api/lead/upsert \
  -H "Content-Type: application/json" \
  -H "X-Api-Key: $API_KEY" \
  -d '{
        "chat_id": "123456789",
        "username": "rahim_traders",
        "name": "Rahim",
        "company": "ABC Traders",
        "product_interest": "Odoo ERP",
        "requirement": "Sales, inventory and accounting",
        "location": "Dhaka",
        "lead_score": 40
      }'
```

---

## 9. Getting `chat_id` / `telegram_message_id` in n8n

In your n8n webhook that receives Telegram Bot updates
(`https://api.telegram.org/bot<token>/setWebhook` pointed at your
Cloudflare Quick Tunnel URL + `/webhook/telegram`, per the free-tunnel
setup in brief section 14), the incoming JSON body looks like:

```json
{
  "update_id": 123456,
  "message": {
    "message_id": 1834,
    "from": { "id": 987654321, "username": "rahim_traders", "first_name": "Rahim" },
    "chat": { "id": 987654321, "type": "private" },
    "text": "I need an ERP system.",
    "contact": { "phone_number": "8801700000000" }
  }
}
```

Map these into the Odoo API payload as:
- `message.chat.id` → `chat_id`
- `message.from.username` → `username`
- `message.message_id` → `telegram_message_id`
- `message.contact.phone_number` (only present if the customer tapped
  "Share phone number") → `phone`

To send the AI reply back to the customer, your n8n "HTTP Request" node
should call the Telegram Bot API directly (free, no cost per message,
unlike WhatsApp's paid template messages):
```
POST https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/sendMessage
{ "chat_id": "<chat_id>", "text": "<AI reply>" }
```

---

## 10. Security notes (per brief section 15)

- The API is **deny-by-default**: no system parameter configured = every
  request rejected with 401.
- Do not expose Odoo's port (8069) through the Cloudflare tunnel or any
  public URL — only n8n's webhook needs to be public. Odoo should only be
  reachable from n8n over the internal Docker network.
- Rotate the `telegram_crm_connector.api_key` value if it is ever
  accidentally committed, logged, or shown on a screen share. Do the same
  for your `TELEGRAM_BOT_TOKEN` (Telegram's equivalent of Meta's access
  token) — keep it in n8n Credentials / environment variables only.
- All write operations run under `sudo()` inside the controller — this is
  intentional (n8n has no Odoo user session) but means the API key is
  effectively a master key for lead data. Treat it like a password.
