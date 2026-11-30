"""Thin Claude wrapper. Falls back to a deterministic heuristic when no API key is set,
so the platform (and its tests) run fully offline."""
import json
import re

from .config import settings


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


def ask_claude(system: str, prompt: str, max_tokens: int = 800) -> str | None:
    if not settings.anthropic_api_key:
        return None
    msg = _client().messages.create(
        model=settings.claude_model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in msg.content if b.type == "text")


def ask_json(system: str, prompt: str) -> dict | None:
    text = ask_claude(system + " Respond with a single JSON object only.", prompt)
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
