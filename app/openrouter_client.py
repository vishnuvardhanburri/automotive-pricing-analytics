import os
from typing import Any

import requests


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def _maybe_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    site = os.getenv("OPENROUTER_SITE_URL")
    title = os.getenv("OPENROUTER_APP_NAME")
    if site:
        headers["HTTP-Referer"] = site
    if title:
        headers["X-Title"] = title
    return headers


def chat_completion(*, system: str, messages: list[dict[str, Any]], api_key: str, model: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "temperature": 0.2,
        "max_tokens": 1200,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        **_maybe_headers(),
    }

    resp = requests.post(OPENROUTER_URL, json=payload, headers=headers, timeout=45)
    resp.raise_for_status()
    data = resp.json()

    try:
        return data["choices"][0]["message"]["content"]
    except Exception:  # pragma: no cover
        # Keep the error readable in Streamlit.
        return str(data)

