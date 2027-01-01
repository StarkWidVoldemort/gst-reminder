"""Ask a model (main provider, then backup) whether to remind today.

Only anonymous facts go out: no names, phone numbers or GSTINs.
"""

import json
import time
import urllib.request

from .config import Settings

SYSTEM = (
    "You schedule polite reminders asking an accounting client to send GST bills. "
    "Avoid nagging, but make sure the filing is not late. "
    'Reply with JSON only: {"action":"send"|"wait","tone":"gentle"|"urgent","reason":"<why, in 3 to 10 words>"}'
)


def parse_decision(text: str) -> dict:
    """Accept JSON even if the model wraps it in prose or code fences."""
    data = json.loads(text[text.index("{") : text.rindex("}") + 1])
    if data.get("action") not in ("send", "wait") or data.get("tone") not in ("gentle", "urgent"):
        raise ValueError("unexpected action or tone")
    return {"action": data["action"], "tone": data["tone"], "reason": str(data.get("reason", ""))}


SECONDS_BETWEEN_CALLS = 6  # Groq's free plan allows 10 requests a minute
_last_call = 0.0


def _ask_one(base_url: str, api_key: str, model: str, facts: dict) -> dict:
    body = {
        "model": model,
        "temperature": 0,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(facts)},
        ],
    }
    # Without a User-Agent, Cloudflare can reject Python's default one (error 1010).
    headers = {"Content-Type": "application/json", "User-Agent": "gst-reminder/0.1"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        f"{base_url}/chat/completions", json.dumps(body).encode(), headers
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        reply = json.load(response)
    return parse_decision(reply["choices"][0]["message"]["content"])


def ask_llm(facts: dict, settings: Settings) -> dict:
    """Try the main provider, then the backup. Raises if both fail."""
    global _last_call
    time.sleep(max(0.0, SECONDS_BETWEEN_CALLS - (time.monotonic() - _last_call)))
    _last_call = time.monotonic()
    providers = [("main", settings.llm_base_url, settings.llm_api_key, settings.llm_model)]
    if settings.backup_base_url:
        providers.append(("backup", settings.backup_base_url,
                          settings.backup_api_key, settings.backup_model))
    error = None
    for name, url, key, model in providers:
        try:
            return _ask_one(url, key, model, facts)
        except Exception as e:  # limits, outages and bad replies all move on
            print(f"  {name} model failed: {e}")
            error = e
    raise error
