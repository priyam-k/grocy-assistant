"""Products and the lists Grocy is organised by (locations, units, stores, groups...), plus grocy_help."""
from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

from ..grocy import GrocyError, fmt_num, to_float, to_int
from .base import BOOL, Base, INT, NUM, STR, Tool, ToolError, action, cap, d, obj, strip_html


GUIDE = (Path(__file__).parent.parent / "grocy_guide.md").read_text()


NEW_PRODUCT = obj(
    {
        "name": d(STR, "Clean generic name in the style of existing products, e.g. 'Fennel seeds'."),
        "location_id": d(INT, "Where it is normally kept."),
        "qu_id": d(INT, "Quantity unit id used for stock, purchase and consumption."),
        "product_group_id": INT,
        "default_best_before_days": d(INT, "Typical shelf life in days; -1 if it never expires."),
        "min_stock_amount": d(NUM, "Below this amount Grocy treats it as missing. Default 0."),
        "default_best_before_days_after_open": d(INT, "Shelf life in days once opened."),
        "store_id": d(INT, "Store it is usually bought at."),
        "description": STR,
        "parent_product_id": d(INT, "Generic parent product this is a variant of."),
    },
    ["name", "location_id", "qu_id"],
)


# kind -> (Grocy entity, word shown to the user)
MASTER = {
    "location": ("locations", "location"),
    "quantity_unit": ("quantity_units", "unit"),
    "store": ("shopping_locations", "store"),
    "product_group": ("product_groups", "product group"),
    "shopping_list": ("shopping_lists", "shopping list"),
    "meal_plan_section": ("meal_plan_sections", "meal plan section"),
    "task_category": ("task_categories", "task category"),
    "battery": ("batteries", "battery"),
    "equipment": ("equipment", "equipment"),
}


MASTER_FIELDS = {
    "name": STR,
    "name_plural": d(STR, "Quantity units only."),
    "is_freezer": d(BOOL, "Locations only."),
    "description": d(STR, "Not for meal plan sections."),
    "charge_interval_days": d(INT, "Batteries only: remind to charge every N days."),
}


TOOLS: list[Tool] = [
    Tool(
        "search_products",
        "Fuzzy-search products by name, or look one up by its barcode digits. Returns the closest matches with current stock. "
        "The catalog in the system prompt is usually enough; use this when it may be stale or truncated.",
        obj({"query": STR}, ["query"]),
        "Looking up products",
    ),
    Tool(
        "get_product_details",
        "Master data of one product: units, unit conversions, default location, shelf life, minimum "
        "stock, barcodes, parent product, last and average price and recent price history. Use before "
        "converting between units.",
        obj({"product_id": INT}, ["product_id"]),
        "Checking product details",
    ),
    Tool(
        "get_master_data",
        "Fresh list of locations, quantity units, stores, product groups, shopping lists, meal plan "
        "sections (breakfast, dinner...), task categories, household members (users), batteries or equipment.",
        obj({"kind": {"type": "string", "enum": ["locations", "quantity_units", "stores", "product_groups", "shopping_lists",
                                                 "meal_plan_sections", "task_categories", "users", "batteries", "equipment"]}}, ["kind"]),
        "Checking Grocy settings",
    ),
    Tool(
        "grocy_help",
        "Reference guide to Grocy itself: what its features are, how they work and where to find them "
        "in Grocy's menus, plus this household's Grocy version and which features are switched on. "
        "Call this before answering any question about Grocy as an app (\"can Grocy do X\", \"how do "
        "minimum stock amounts work\", \"where do I change Y\") instead of answering from memory.",
        obj({}),
        "Reading the Grocy guide",
    ),
    Tool(
        "create_product",
        "Create a product without adding stock (for stock use add_purchases with new_product). The user confirms.",
        NEW_PRODUCT,
        "Preparing new product",
        "gated",
    ),
    Tool(
        "update_product",
        "Edit a product's master data. Only the given fields change. The user confirms.",
        obj(
            {
                "product_id": INT,
                "name": STR,
                "description": STR,
                "location_id": INT,
                "product_group_id": INT,
                "min_stock_amount": NUM,
                "default_best_before_days": INT,
                "default_best_before_days_after_open": INT,
                "default_best_before_days_after_freezing": INT,
                "default_best_before_days_after_thawing": INT,
                "store_id": d(INT, "Default store."),
                "due_type": {"type": "string", "enum": ["best_before", "expiration"], "description": "best_before: still usable after the date. expiration: unsafe after the date."},
                "parent_product_id": d(INT, "Make this a variant of a generic parent product; 0 removes the parent."),
                "active": d(BOOL, "false hides a product that is no longer used (it is not deleted)."),
                "quick_consume_amount": d(NUM, "Amount Grocy's one-tap consume button takes."),
                "calories": d(NUM, "Per stock unit."),
                "treat_opened_as_out_of_stock": BOOL,
                "should_not_be_frozen": BOOL,
                "hide_on_stock_overview": BOOL,
            },
            ["product_id"],
        ),
        "Preparing product change",
        "gated",
    ),
    Tool(
        "create_master_item",
        "Create a location, quantity unit, store, product group, shopping list, meal plan section, "
        "task category, battery or piece of equipment. The user confirms.",
        obj({"kind": {"type": "string", "enum": list(MASTER)}, **MASTER_FIELDS}, ["kind", "name"]),
        "Preparing new entry",
        "gated",
    ),
    Tool(
        "update_master_item",
        "Rename or edit a location, quantity unit, store, product group, shopping list, meal plan "
        "section, task category, battery or piece of equipment. Only the given fields change. The user confirms.",
        obj({"kind": {"type": "string", "enum": list(MASTER)}, "id": INT, **MASTER_FIELDS}, ["kind", "id"]),
        "Preparing change",
        "gated",
    ),
    Tool(
        "add_product_barcode",
        "Attach a barcode to a product so it can be found by scanning. The user confirms.",
        obj({"product_id": INT, "barcode": STR, "amount": d(NUM, "How many stock units one scan of this pack means."), "store_id": INT, "note": STR}, ["product_id", "barcode"]),
        "Preparing barcode",
        "gated",
    ),
    Tool(
        "add_unit_conversion",
        "Teach Grocy that 1 of one unit equals `factor` of another (e.g. 1 pack = 12 pieces). With "
        "product_id it applies to that product only, otherwise everywhere. The user confirms.",
        obj({"from_unit_id": INT, "to_unit_id": INT, "factor": NUM, "product_id": INT}, ["from_unit_id", "to_unit_id", "factor"]),
        "Preparing unit conversion",
        "gated",
    ),
]


class Products(Base):
    def check_new_product(self, np: dict) -> dict:
        name = str(np.get("name", "")).strip()
        if not name:
            raise ToolError("new_product needs a name.")
        clash = next((p for p in self.cat.products.values() if p["name"].strip().lower() == name.lower()), None)
        if clash:
            raise ToolError(f"A product named {clash['name']!r} already exists with id {clash['id']}. Use that product_id.")
        qu = to_int(np.get("qu_id"))
        if qu not in self.cat.units:
            raise ToolError(f"There is no quantity unit with id {np.get('qu_id')}.")
        fields = {
            "name": name,
            "location_id": self.need_location(np.get("location_id")),
            "qu_id_stock": qu,
            "qu_id_purchase": qu,
            "qu_id_consume": qu,
            "qu_id_price": qu,
            "min_stock_amount": to_float(np.get("min_stock_amount")),
            "default_best_before_days": to_int(np.get("default_best_before_days")) or 0,
        }
        group = to_int(np.get("product_group_id"))
        if group:
            if group not in self.cat.groups:
                raise ToolError(f"There is no product group with id {group}.")
            fields["product_group_id"] = group
        if np.get("default_best_before_days_after_open") is not None:
            fields["default_best_before_days_after_open"] = to_int(np["default_best_before_days_after_open"]) or 0
        if np.get("store_id"):
            if to_int(np["store_id"]) not in self.cat.stores:
                raise ToolError(f"There is no store with id {np['store_id']}.")
            fields["shopping_location_id"] = to_int(np["store_id"])
        if np.get("description"):
            fields["description"] = str(np["description"])
        if np.get("parent_product_id"):
            if not self.cat.product(np["parent_product_id"]):
                raise ToolError(f"There is no product with id {np['parent_product_id']} to use as parent.")
            fields["parent_product_id"] = to_int(np["parent_product_id"])
        return fields

    async def r_search_products(self, inp: dict) -> Any:
        query = str(inp.get("query", "")).lower().strip()
        if not query:
            raise ToolError("query is empty.")
        await self.cat.refresh(force=True)
        if re.fullmatch(r"[\d\s-]{6,}", query):
            code = re.sub(r"\D", "", query)
            hit = await self.g.objects("product_barcodes", [f"barcode={code}"])
            if not hit:
                return "No product has that barcode yet. If the user says which product it is, add_product_barcode can attach it."
            pid = to_int(hit[0]["product_id"])
            return [{"product_id": pid, "name": self.cat.product_name(pid), "in_stock": self.cat.amount(pid, await self.stock_amount(pid))}]
        words = query.split()
        scored = []
        for p in self.cat.products.values():
            name = p["name"].lower()
            score = difflib.SequenceMatcher(None, query, name).ratio()
            if query in name:
                score = max(score, 0.9)
            elif words and all(any(w in part or difflib.SequenceMatcher(None, w, part).ratio() > 0.8 for part in name.split()) for w in words):
                score = max(score, 0.8)
            if score >= 0.5:
                scored.append((score, p))
        scored.sort(key=lambda s: -s[0])
        stock = {to_int(s["product_id"]): s for s in await self.g.get("/stock")}
        return [
            {
                "product_id": p["id"],
                "name": p["name"],
                "in_stock": self.cat.amount(p["id"], stock.get(int(p["id"]), {}).get("amount", 0)),
                "location": self.cat.location_name(p.get("location_id")),
            }
            for _, p in scored[:8]
        ] or "No product matches. It may not exist yet."

    async def r_get_product_details(self, inp: dict) -> Any:
        pid = to_int(inp.get("product_id"))
        p = await self.need_product(pid)
        details = await self.g.get(f"/stock/products/{pid}")
        conversions = await self.g.objects("quantity_unit_conversions_resolved", [f"product_id={pid}"])
        try:
            history = await self.g.get(f"/stock/products/{pid}/price-history") or []
        except GrocyError:
            history = []
        return {
            "active": to_int(p.get("active", 1)) != 0,
            "parent_product": self.cat.product_name(p["parent_product_id"]) if p.get("parent_product_id") else None,
            "product_group": self.cat.groups.get(to_int(p.get("product_group_id")) or -1, {}).get("name"),
            "default_store": self.cat.stores.get(to_int(p.get("shopping_location_id")) or -1, {}).get("name"),
            "due_type": "expiration" if to_int(p.get("due_type")) == 2 else "best_before",
            "last_used": details.get("last_used"),
            "price_history": [
                {"date": str(h.get("date"))[:10], "price_per_unit": h.get("price"), "store": (h.get("shopping_location") or {}).get("name")}
                for h in history[-6:]
            ],
            "product_id": pid,
            "name": p["name"],
            "description": strip_html(p.get("description")),
            "stock_unit": self.cat.unit_name(p.get("qu_id_stock")),
            "purchase_unit": self.cat.unit_name(p.get("qu_id_purchase")),
            "unit_conversions": [
                f"1 {self.cat.unit_name(c['from_qu_id'])} = {fmt_num(c['factor'])} {self.cat.unit_name(c['to_qu_id'], c['factor'])}"
                for c in conversions
                if to_int(c["from_qu_id"]) != to_int(c["to_qu_id"]) and to_int(c["to_qu_id"]) == to_int(p.get("qu_id_stock"))
            ],
            "default_location": self.cat.location_name(p.get("location_id")),
            "default_best_before_days": p.get("default_best_before_days"),
            "default_best_before_days_after_open": p.get("default_best_before_days_after_open"),
            "min_stock_amount": fmt_num(p.get("min_stock_amount")),
            "in_stock": self.cat.amount(pid, details.get("stock_amount")),
            "last_purchased": details.get("last_purchased"),
            "last_price_per_unit": details.get("last_price"),
            "average_price_per_unit": details.get("avg_price"),
            "barcodes": [b["barcode"] for b in details.get("product_barcodes") or []],
            "calories_per_unit": p.get("calories"),
            "quick_consume_amount": p.get("quick_consume_amount"),
        }

    async def r_get_master_data(self, inp: dict) -> Any:
        await self.cat.refresh(force=True)
        kind = str(inp.get("kind"))
        if kind == "users":
            return [{"id": i, "name": n} for i, n in sorted((await self.users()).items())] or "No users could be read."
        if kind in ("meal_plan_sections", "task_categories", "equipment"):
            rows = await self.g.objects(kind, order="name")
            return [{"id": to_int(r["id"]), "name": r["name"], **({"description": strip_html(r["description"])} if r.get("description") else {})} for r in rows if r.get("name")] or "None yet."
        if kind == "batteries":
            return await self.r_get_batteries({})
        source = {
            "locations": self.cat.locations,
            "quantity_units": self.cat.units,
            "stores": self.cat.stores,
            "product_groups": self.cat.groups,
            "shopping_lists": self.cat.lists,
        }.get(str(inp.get("kind")))
        if source is None:
            raise ToolError("Unknown kind.")
        return [{"id": i, "name": r["name"]} for i, r in sorted(source.items())] or "None yet."

    async def r_grocy_help(self, inp: dict) -> Any:
        try:
            info = await self.g.get("/system/info") or {}
            version = (info.get("grocy_version") or {}).get("Version") or "unknown"
        except GrocyError:
            version = "unknown"
        flags = {k: bool(v) for k, v in sorted(self.cat.config.items()) if k.startswith("FEATURE_FLAG_")}
        return {
            "this_household": {
                "grocy_version": version,
                "currency": self.cat.currency,
                "features_switched_off": [k.removeprefix("FEATURE_FLAG_") for k, on in flags.items() if not on] or "none",
            },
            "guide": GUIDE,
        }

    async def p_create_product(self, inp: dict) -> list[dict]:
        fields = self.check_new_product(inp)
        detail = f"{self.cat.location_name(fields['location_id'])} · counted in {self.cat.unit_name(fields['qu_id_stock'], 2)}"
        return [action("create_product", "new", fields["name"], detail, fields=fields)]

    async def p_update_product(self, inp: dict) -> list[dict]:
        p = await self.need_product(inp.get("product_id"))
        fields, changes = {}, []
        if inp.get("name"):
            fields["name"] = str(inp["name"]).strip()
            changes.append(f"rename to {fields['name']}")
        if inp.get("description") is not None:
            fields["description"] = str(inp["description"])
            changes.append("new description")
        if inp.get("location_id"):
            fields["location_id"] = self.need_location(inp["location_id"])
            changes.append(f"kept in {self.cat.location_name(fields['location_id'])}")
        if inp.get("product_group_id"):
            if to_int(inp["product_group_id"]) not in self.cat.groups:
                raise ToolError("Unknown product group.")
            fields["product_group_id"] = to_int(inp["product_group_id"])
            changes.append(f"group {self.cat.groups[fields['product_group_id']]['name']}")
        if inp.get("store_id"):
            if to_int(inp["store_id"]) not in self.cat.stores:
                raise ToolError("Unknown store.")
            fields["shopping_location_id"] = to_int(inp["store_id"])
            changes.append(f"default store {self.cat.stores[fields['shopping_location_id']]['name']}")
        if inp.get("min_stock_amount") is not None:
            fields["min_stock_amount"] = to_float(inp["min_stock_amount"])
            changes.append(f"minimum stock {fmt_num(fields['min_stock_amount'])}")
        for key, label in (("default_best_before_days", "shelf life"), ("default_best_before_days_after_open", "shelf life after opening"),
                           ("default_best_before_days_after_freezing", "shelf life after freezing"), ("default_best_before_days_after_thawing", "shelf life after thawing")):
            if inp.get(key) is not None:
                fields[key] = to_int(inp[key]) or 0
                changes.append(f"{label} {'never expires' if fields[key] == -1 else str(fields[key]) + ' days'}")
        if inp.get("due_type") in ("best_before", "expiration"):
            fields["due_type"] = 2 if inp["due_type"] == "expiration" else 1
            changes.append("date is a hard expiry date" if fields["due_type"] == 2 else "date is a best-before date")
        if inp.get("parent_product_id") is not None:
            parent = to_int(inp["parent_product_id"])
            if parent:
                if parent == int(p["id"]):
                    raise ToolError("A product cannot be its own parent.")
                fields["parent_product_id"] = int((await self.need_product(parent))["id"])
                changes.append(f"variant of {self.cat.product_name(parent)}")
            else:
                fields["parent_product_id"] = None
                changes.append("no longer a variant of another product")
        if inp.get("active") is not None:
            fields["active"] = 1 if inp["active"] else 0
            changes.append("in use again" if inp["active"] else "hidden as no longer used")
        for key, label in (("quick_consume_amount", "quick-use amount"), ("calories", "calories per unit")):
            if inp.get(key) is not None:
                fields[key] = to_float(inp[key])
                changes.append(f"{label} {fmt_num(fields[key])}")
        for key, yes, no in (("treat_opened_as_out_of_stock", "opened packs count as used up", "opened packs still count as stock"),
                             ("should_not_be_frozen", "should not be frozen", "may be frozen"),
                             ("hide_on_stock_overview", "hidden from Grocy's stock overview", "shown on Grocy's stock overview")):
            if inp.get(key) is not None:
                fields[key] = 1 if inp[key] else 0
                changes.append(yes if inp[key] else no)
        if not fields:
            raise ToolError("No changes were given.")
        return [action("update_product", "edit", p["name"], cap("; ".join(changes)), product_id=int(p["id"]), fields=fields)]

    def master_fields(self, kind: str, inp: dict) -> tuple[dict, list[str]]:
        body: dict[str, Any] = {}
        changes: list[str] = []
        if inp.get("name_plural") and kind == "quantity_unit":
            body["name_plural"] = str(inp["name_plural"]).strip()
            changes.append(f"plural {body['name_plural']}")
        if inp.get("is_freezer") is not None and kind == "location":
            body["is_freezer"] = 1 if inp["is_freezer"] else 0
            changes.append("a freezer" if inp["is_freezer"] else "not a freezer")
        if inp.get("description") is not None and kind != "meal_plan_section":
            body["description"] = str(inp["description"])
            changes.append("description")
        if inp.get("charge_interval_days") is not None and kind == "battery":
            body["charge_interval_days"] = to_int(inp["charge_interval_days"]) or 0
            changes.append(f"charge every {body['charge_interval_days']} days")
        return body, changes

    async def master_clash(self, entity: str, name: str, own_id: int = 0) -> None:
        for r in await self.g.objects(entity):
            if str(r.get("name") or "").strip().lower() == name.lower() and to_int(r["id"]) != own_id:
                raise ToolError(f"{name!r} already exists with id {r['id']}.")

    async def p_create_master_item(self, inp: dict) -> list[dict]:
        kind, name = str(inp.get("kind")), str(inp.get("name", "")).strip()
        if kind not in MASTER or not name:
            raise ToolError("kind and name are required.")
        entity, word = MASTER[kind]
        await self.master_clash(entity, name)
        body, _ = self.master_fields(kind, inp)
        if kind == "quantity_unit":
            body.setdefault("name_plural", name)
        return [action("create_master", "new", name, f"New {word}", entity=entity, body={"name": name, **body})]

    async def p_update_master_item(self, inp: dict) -> list[dict]:
        kind = str(inp.get("kind"))
        if kind not in MASTER:
            raise ToolError("Unknown kind.")
        entity, word = MASTER[kind]
        row = await self.need_row(entity, inp.get("id"), word)
        body, changes = self.master_fields(kind, inp)
        name = str(inp.get("name") or "").strip()
        if name and name != row.get("name"):
            await self.master_clash(entity, name, to_int(row["id"]))
            body["name"] = name
            changes.insert(0, f"rename to {name}")
        if not body:
            raise ToolError("No changes were given.")
        return [action("update_master", "edit", row.get("name") or word, f"{word.capitalize()}: " + ", ".join(changes), entity=entity, row_id=to_int(row["id"]), body=body)]

    async def p_add_product_barcode(self, inp: dict) -> list[dict]:
        p = await self.need_product(inp.get("product_id"))
        code = re.sub(r"\s", "", str(inp.get("barcode") or ""))
        if len(code) < 4:
            raise ToolError("That does not look like a barcode.")
        taken = await self.g.objects("product_barcodes", [f"barcode={code}"])
        if taken:
            raise ToolError(f"That barcode already belongs to {self.cat.product_name(taken[0]['product_id'])}.")
        body: dict[str, Any] = {"product_id": int(p["id"]), "barcode": code}
        detail = f"Barcode {code}"
        if inp.get("amount") is not None:
            body["amount"] = self.need_amount(inp["amount"])
            detail += f" · one scan = {self.cat.amount(p['id'], body['amount'])}"
        if inp.get("store_id"):
            if to_int(inp["store_id"]) not in self.cat.stores:
                raise ToolError("Unknown store.")
            body["shopping_location_id"] = to_int(inp["store_id"])
        if inp.get("note"):
            body["note"] = str(inp["note"])
        return [action("create_row", "new", p["name"], detail, entity="product_barcodes", body=body, summary=f"Barcode {code} attached to {p['name']}")]

    async def p_add_unit_conversion(self, inp: dict) -> list[dict]:
        src, dst, factor = to_int(inp.get("from_unit_id")), to_int(inp.get("to_unit_id")), to_float(inp.get("factor"))
        if src not in self.cat.units or dst not in self.cat.units or src == dst:
            raise ToolError("from_unit_id and to_unit_id must be two different existing quantity units.")
        if factor <= 0:
            raise ToolError("factor must be greater than 0.")
        body: dict[str, Any] = {"from_qu_id": src, "to_qu_id": dst, "factor": factor}
        title = "Unit conversion"
        query = [f"from_qu_id={src}", f"to_qu_id={dst}"]
        if inp.get("product_id"):
            p = await self.need_product(inp["product_id"])
            body["product_id"], title = int(p["id"]), p["name"]
            query.append(f"product_id={p['id']}")
        existing = [r for r in await self.g.objects("quantity_unit_conversions", query) if bool(r.get("product_id")) == bool(body.get("product_id"))]
        if existing:
            raise ToolError(f"That conversion already exists (1 {self.cat.unit_name(src)} = {fmt_num(existing[0]['factor'])} {self.cat.unit_name(dst, 2)}).")
        text = f"1 {self.cat.unit_name(src)} = {fmt_num(factor)} {self.cat.unit_name(dst, factor)}"
        return [action("create_row", "new", title, text, entity="quantity_unit_conversions", body=body, summary=f"Saved: {text}")]

    async def x_create_product(self, fields) -> dict:
        pid = await self.g.create("products", fields)
        await self.cat.refresh(force=True)
        return {"summary": f"Created product {fields['name']}", "created_product_id": pid}

    async def x_update_product(self, product_id, fields) -> dict:
        await self.g.put(f"/objects/products/{product_id}", fields)
        await self.cat.refresh(force=True)
        return {"summary": f"Updated {self.cat.product_name(product_id)}"}

    async def x_create_master(self, entity, body) -> dict:
        new_id = await self.g.create(entity, body)
        await self.cat.refresh(force=True)
        return {"summary": f"Created {body['name']}", "created_id": new_id}

    async def x_update_master(self, entity, row_id, body) -> dict:
        await self.g.put(f"/objects/{entity}/{row_id}", body)
        await self.cat.refresh(force=True)
        return {"summary": "Updated"}
