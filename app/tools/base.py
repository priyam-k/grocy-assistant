"""What every tool area shares: the Tool record, schema shorthands, small text helpers and the
Toolbox base class (lookups, input checks, and the read / plan / execute dispatch)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..grocy import Catalog, Grocy, GrocyError, actor_email, to_float, to_int

NEVER = "2999-12-31"


class ToolError(Exception):
    """Bad input from the model; the message goes back to it as an error result."""


def obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def arr(items: dict, desc: str = "") -> dict:
    return {"type": "array", "items": items, "description": desc, "minItems": 1}


INT = {"type": "integer"}
NUM = {"type": "number"}
STR = {"type": "string"}
BOOL = {"type": "boolean"}
DATE = {"type": "string", "description": "YYYY-MM-DD"}


def d(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    label: str  # shown in the chat while the tool runs
    kind: str = "read"  # read | auto (write, runs immediately) | gated (write, needs a tap) | ask
    feature: str = ""  # Grocy feature flag that must be on

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


def cap(text: str) -> str:
    """Upper-case the first letter only (str.capitalize would lower-case names in the rest)."""
    return text[:1].upper() + text[1:]


def strip_html(text: str | None) -> str:
    return re.sub(r"\s+\n", "\n", re.sub(r"<[^>]+>", " ", text or "")).strip()


def parse_date(value: Any, field: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ToolError(f"{field} must be a date like 2026-01-31, got {value!r}")


def nice_date(iso: str | None) -> str:
    if not iso:
        return ""
    if iso.startswith("2999"):
        return "never expires"
    try:
        dt = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return dt.strftime("%b %-d") if dt.year == date.today().year else dt.strftime("%b %-d, %Y")


def signed(note: str | None) -> str | None:
    """Grocy books every API change under the API key's owner, so name the person in the note."""
    who = actor_email.get()
    if not who or who.endswith("@local"):
        return note
    return f"{note} (via Pantry: {who})" if note else f"via Pantry: {who}"


def action(op: str, kind: str, title: str, detail: str, **args: Any) -> dict:
    return {"op": op, "kind": kind, "title": title, "detail": detail, "args": args}


class Base:
    builtin: dict[str, Tool] = {}  # every built-in tool by name; filled in by the package

    def __init__(self, grocy: Grocy, catalog: Catalog, today=date.today, extras=None):
        self.g = grocy
        self.cat = catalog
        self.today = today
        self.extras = extras  # app.extras.Extras: tools defined in data/tools.yaml
        self.by_name: dict[str, Tool] = {**self.builtin, **({t.name: t for t in extras.tools()} if extras else {})}

    def enabled(self) -> list[Tool]:
        return [t for t in self.by_name.values() if not t.feature or self.cat.feature(t.feature)]

    def is_extra(self, name: str) -> bool:
        return bool(self.extras) and name in self.extras.by_name

    async def need_product(self, product_id: Any) -> dict:
        p = self.cat.product(product_id)
        if not p:
            await self.cat.refresh(force=True)
            p = self.cat.product(product_id)
        if not p:
            raise ToolError(f"There is no product with id {product_id}. Use an id from the catalog or search_products.")
        return p

    def need_location(self, location_id: Any) -> int:
        lid = to_int(location_id)
        if lid not in self.cat.locations:
            raise ToolError(f"There is no location with id {location_id}.")
        return lid

    def need_amount(self, value: Any, field: str = "amount") -> float:
        amount = to_float(value)
        if amount <= 0:
            raise ToolError(f"{field} must be greater than 0.")
        return amount

    async def need_row(self, entity: str, row_id: Any, what: str) -> dict:
        rid = to_int(row_id)
        rows = await self.g.objects(entity, [f"id={rid}"]) if rid else []
        if not rows:
            raise ToolError(f"There is no {what} with id {row_id}.")
        return rows[0]

    async def users(self) -> dict[int, str]:
        try:
            return {int(u["id"]): u.get("display_name") or u.get("username") or f"user {u['id']}" for u in await self.g.get("/users")}
        except GrocyError:
            return {}

    async def need_user(self, user_id: Any) -> tuple[int, str]:
        users = await self.users()
        if to_int(user_id) not in users:
            raise ToolError(f"There is no user with id {user_id}. Known: {users}")
        return to_int(user_id), users[to_int(user_id)]

    async def stock_amount(self, product_id: int) -> float:
        details = await self.g.get(f"/stock/products/{product_id}")
        return to_float(details.get("stock_amount"))

    async def read(self, name: str, inp: dict) -> Any:
        if self.is_extra(name):
            return await self.extras.call(name, inp)
        await self.cat.refresh()
        return await getattr(self, f"r_{name}")(inp)

    async def plan(self, name: str, inp: dict) -> list[dict]:
        """Validate a write tool's input and split it into user-readable actions."""
        if self.is_extra(name):
            return self.extras.plan(name, inp)
        await self.cat.refresh()
        actions = await getattr(self, f"p_{name}")(inp)
        if not actions:
            raise ToolError("Nothing to do: no items were given.")
        return actions

    def items(self, inp: dict) -> list[dict]:
        items = inp.get("items")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ToolError("items must be a list of objects.")
        return items

    async def execute(self, act: dict) -> dict:
        """Run one planned action. Never raises: returns {ok, summary|error, transaction_id?}."""
        try:
            result = await getattr(self, f"x_{act['op']}")(**act["args"])
            return {"ok": True, **result}
        except (GrocyError, ToolError) as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # keep one bad item from sinking the rest
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    async def x_extra(self, tool: str, inp: dict) -> dict:
        if not self.extras:
            raise ToolError(f"The tool {tool} is no longer set up.")
        return await self.extras.run(tool, inp)

    @staticmethod
    def booked(rows: Any, summary: str, **extra: Any) -> dict:
        tid = rows[0].get("transaction_id") if isinstance(rows, list) and rows else None
        return {"summary": summary, **({"transaction_id": tid} if tid else {}), **extra}

    # Generic create and edit of one row; the plan step has already validated entity, id and body.
    async def x_create_row(self, entity, body, summary) -> dict:
        new_id = await self.g.create(entity, body)
        return {"summary": summary, "created_id": new_id}

    async def x_update_row(self, entity, row_id, body, summary) -> dict:
        await self.g.put(f"/objects/{entity}/{row_id}", body)
        return {"summary": summary}

    # Only ever reached from a confirmation card the user approved (see the gated tools above).
    DELETABLE = {"meal_plan", "tasks"}

    async def x_delete_row(self, entity, row_id, summary) -> dict:
        if entity not in self.DELETABLE:
            raise GrocyError(f"Deleting {entity} is not allowed here.")
        await self.g.request("DELETE", f"/objects/{entity}/{row_id}")
        return {"summary": summary}
