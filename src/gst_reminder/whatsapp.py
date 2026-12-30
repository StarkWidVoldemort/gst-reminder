"""Send an approved template through the official WhatsApp Cloud API."""

import json
import urllib.error
import urllib.request

from .config import Settings


def build_payload(phone: str, template: str, language: str, params: list[str]) -> dict:
    return {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}
            ],
        },
    }


def send_template(phone: str, template: str, params: list[str], settings: Settings) -> str:
    """Return the WhatsApp message id. Raises RuntimeError on failure."""
    if not settings.wa_token or not settings.wa_phone_id:
        raise RuntimeError("WHATSAPP_TOKEN or WHATSAPP_PHONE_NUMBER_ID is empty")
    url = f"https://graph.facebook.com/{settings.wa_version}/{settings.wa_phone_id}/messages"
    payload = build_payload(phone, template, settings.template_language, params)
    request = urllib.request.Request(
        url,
        json.dumps(payload).encode(),
        {"Authorization": f"Bearer {settings.wa_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)["messages"][0]["id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')}") from None
    except (OSError, ValueError, KeyError, IndexError) as e:
        raise RuntimeError(f"send failed: {e}") from None
