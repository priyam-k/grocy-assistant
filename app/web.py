"""Reading links and searching the web, through the tools Anthropic runs on its own servers.

Nothing is fetched from this machine: the API opens the page or runs the search in the middle of
a request and puts the result into the reply. What is left for us is to offer the tools, keep the
history valid when such a call was left hanging, and show where an answer came from.
"""
from __future__ import annotations

from typing import Any

from . import config

LABELS = {"web_search": "Searching the web", "web_fetch": "Reading the page"}


def specs() -> list[dict]:
    if not config.WEB_ACCESS:
        return []
    # "direct" keeps results as plain blocks in the reply instead of going through a code sandbox.
    return [
        {
            "type": "web_search_20260318", "name": "web_search", "allowed_callers": ["direct"], "max_uses": 4,
            "user_location": {"type": "approximate", "timezone": config.TIMEZONE},
        },
        {
            "type": "web_fetch_20260318", "name": "web_fetch", "allowed_callers": ["direct"], "max_uses": 5,
            "max_content_tokens": 15000,
        },
    ]


def drop_unanswered(messages: list[dict]) -> list[dict]:
    """Remove web calls that never got a result.

    A web call made in the same step as one of our own tools runs only once those tools have
    answered. If the person types something else instead, or the turn breaks off, it never runs,
    and the API refuses a history that contains it.
    """
    blocks = [b for m in messages if isinstance(m["content"], list) for b in m["content"]]
    answered = {b.get("tool_use_id") for b in blocks}
    if all(b["type"] != "server_tool_use" or b["id"] in answered for b in blocks):
        return messages
    out = []
    for m in messages:
        if m["role"] == "assistant" and isinstance(m["content"], list):
            kept = [b for b in m["content"] if b["type"] != "server_tool_use" or b["id"] in answered]
            if len(kept) != len(m["content"]) and all(b["type"] in ("thinking", "redacted_thinking") for b in kept):
                continue  # nothing was said or done besides the abandoned call
            m = {**m, "content": kept}
        out.append(m)
    return out


def said(blocks: list[dict]) -> str:
    """The text of a reply. Text before and after a web call are separate paragraphs."""
    text, gap = "", False
    for b in blocks:
        if b["type"] == "text":
            if gap and b["text"].strip():
                gap = False
                if text.strip():
                    text = text.rstrip() + "\n\n"
            text += b["text"]
        elif b["type"] == "server_tool_use":
            gap = True
    return text.strip()


def sources(blocks: list[dict]) -> list[dict]:
    """The pages an answer rests on: those it cites from a search, and those it opened."""
    found: dict[str, str] = {}

    def add(url: Any, title: Any) -> None:
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            found[url] = found.get(url) or str(title or "")

    for b in blocks:
        for c in b.get("citations") or []:
            add(c.get("url"), c.get("title"))
        page = b.get("content")
        if b["type"] == "web_fetch_tool_result" and isinstance(page, dict) and page.get("type") == "web_fetch_result":
            add(page.get("url"), (page.get("content") or {}).get("title"))
    return [{"url": url, "title": title} for url, title in found.items()][:6]
