"""Tools added without touching the code: each entry in data/tools.yaml is one HTTP call.

See tools.example.yaml for the format. A GET becomes a read tool that runs straight away;
anything else becomes a write that shows a confirmation card first (DELETE always does).
Entries that do not parse are logged and skipped, so one typo cannot stop the app starting.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import yaml

from . import web
from .tools import BY_NAME, Tool, ToolError, action

log = logging.getLogger("extras")

NAME = re.compile(r"[a-z][a-z0-9_]{1,62}")
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
PLACEHOLDER = re.compile(r"\{(\w+)\}")
ENV = re.compile(r"\$\{(\w+)\}")
MAX_REPLY = 20_000  # characters of a response handed to the model


def env(text: str, tool: str) -> str:
    """Replace ${NAME} with that environment variable, so secrets stay in .env."""

    def sub(m: re.Match) -> str:
        if m.group(1) not in os.environ:
            raise ValueError(f"{tool}: environment variable {m.group(1)} is not set")
        return os.environ[m.group(1)]

    return ENV.sub(sub, text)


class Extra:
    def __init__(self, raw: dict):
        self.name = str(raw.get("name", ""))
        if not NAME.fullmatch(self.name):
            raise ValueError(f"{self.name!r}: name must be lower case letters, digits and underscores")
        if self.name in BY_NAME or self.name in web.LABELS:
            raise ValueError(f"{self.name}: a built-in tool already has this name")
        description = str(raw.get("description", "")).strip()
        if not description:
            raise ValueError(f"{self.name}: description is missing")
        self.method = str(raw.get("method", "GET")).upper()
        if self.method not in METHODS:
            raise ValueError(f"{self.name}: method must be one of {sorted(METHODS)}")
        self.url = env(str(raw.get("url", "")), self.name)
        if not self.url.startswith(("http://", "https://")):
            raise ValueError(f"{self.name}: url must start with http:// or https://")
        self.headers = {str(k): env(str(v), self.name) for k, v in (raw.get("headers") or {}).items()}
        self.title = str(raw.get("title") or self.name.replace("_", " ").capitalize())
        self.in_path = set(PLACEHOLDER.findall(self.url))

        if "schema" in raw:  # a full JSON schema, for nested input
            schema = raw["schema"]
        else:
            props, required = {}, []
            for key, spec in (raw.get("params") or {}).items():
                spec = dict(spec or {})
                if spec.pop("required", False):
                    required.append(key)
                props[key] = {"type": "string", **spec}
            schema = {"type": "object", "properties": props, "required": required, "additionalProperties": False}
        missing = self.in_path - set(schema.get("properties", {}))
        if missing:
            raise ValueError(f"{self.name}: the url uses {sorted(missing)} but no such parameter is defined")

        if self.method == "GET":
            kind = "read"
        elif self.method == "DELETE" or raw.get("confirm", True):
            kind = "gated"
        else:
            kind = "auto"
        self.tool = Tool(self.name, description, schema, str(raw.get("label") or "Working"), kind)

    def describe(self, inp: dict) -> tuple[str, str]:
        """Title and detail line for the confirmation card."""
        shown = {k: v if isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False) for k, v in inp.items()}
        title = PLACEHOLDER.sub(lambda m: str(shown.get(m.group(1), "")), self.title).strip()
        used = set(PLACEHOLDER.findall(self.title))
        detail = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in shown.items() if k not in used)
        return title or self.name, detail

    def request(self, inp: dict) -> dict:
        for key in self.in_path:
            if inp.get(key) in (None, ""):
                raise ToolError(f"{key} is required.")
        url = PLACEHOLDER.sub(lambda m: quote(str(inp[m.group(1)]), safe=""), self.url)
        rest = {k: v for k, v in inp.items() if k not in self.in_path}
        req: dict[str, Any] = {"method": self.method, "url": url, "headers": self.headers}
        if self.method in ("GET", "DELETE"):
            req["params"] = rest
        else:
            req["json"] = rest
        return req


class Extras:
    def __init__(self, path: Path | None = None, client: httpx.AsyncClient | None = None):
        self.by_name: dict[str, Extra] = {}
        self.http = client or httpx.AsyncClient(timeout=30, follow_redirects=False)
        if path and path.exists():
            self.load(path)

    def load(self, path: Path) -> None:
        try:
            doc = yaml.safe_load(path.read_text()) or {}
            entries = doc.get("tools") or []
            if not isinstance(entries, list):
                raise ValueError("'tools' must be a list")
        except Exception as e:
            log.error("%s could not be read, no custom tools loaded: %s", path, e)
            return
        for raw in entries:
            try:
                extra = Extra(raw if isinstance(raw, dict) else {})
                if extra.name in self.by_name:
                    raise ValueError(f"{extra.name}: defined twice")
                self.by_name[extra.name] = extra
            except Exception as e:
                log.error("skipping a custom tool in %s: %s", path, e)
        log.info("custom tools: %s", ", ".join(self.by_name) or "none")

    def tools(self) -> list[Tool]:
        return [e.tool for e in self.by_name.values()]

    async def call(self, name: str, inp: dict) -> Any:
        extra = self.by_name[name]
        try:
            r = await self.http.request(**extra.request(inp))
        except httpx.HTTPError as e:
            raise ToolError(f"{name} could not reach its service: {type(e).__name__}: {e}") from e
        text = r.text[:MAX_REPLY] + (" …(cut short)" if len(r.text) > MAX_REPLY else "")
        if r.status_code >= 400:
            raise ToolError(f"{name} failed with HTTP {r.status_code}: {text[:500]}")
        try:
            return r.json() if len(r.text) <= MAX_REPLY else text
        except ValueError:
            return text or "Done."

    def plan(self, name: str, inp: dict) -> list[dict]:
        extra = self.by_name[name]
        extra.request(inp)  # catches a missing path parameter before the card is shown
        title, detail = extra.describe(inp)
        return [action("extra", "custom", title, detail, tool=name, inp=inp)]

    async def run(self, tool: str, inp: dict) -> dict:
        if tool not in self.by_name:
            raise ToolError(f"The tool {tool} is no longer set up.")
        reply = await self.call(tool, inp)
        title, _ = self.by_name[tool].describe(inp)
        return {"summary": title, "reply": reply}
