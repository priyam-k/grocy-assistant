"""Stock: what is there, purchases, consuming, opening, corrections, transfers, undo, spending."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..grocy import GrocyError, fmt_num, to_float, to_int
from .base import BOOL, Base, DATE, INT, NEVER, NUM, STR, Tool, ToolError, action, arr, d, nice_date, obj, parse_date, signed
from .products import NEW_PRODUCT


TOOLS: list[Tool] = [
    Tool(
        "get_stock",
        "Current stock. With product_id: that product's amount, opened amount, next due date and each "
        "stock entry (with entry ids, locations, prices). Without: every product currently in stock, "
        "optionally limited to one location.",
        obj({"product_id": INT, "location_id": INT}),
        "Checking stock",
    ),
    Tool(
        "get_expiring",
        "Products that are due soon, overdue, expired, or below their minimum stock.",
        obj({"days": d(INT, "How many days ahead counts as 'soon'. Default 5.")}),
        "Checking what is expiring",
    ),
    Tool(
        "get_stock_log",
        "Recent stock bookings (purchases, consumption, corrections), newest first, with the "
        "transaction ids needed for undo_transactions.",
        obj({"product_id": INT, "limit": d(INT, "Default 15, max 50.")}),
        "Looking at recent changes",
    ),
    Tool(
        "add_purchases",
        "Add bought items to stock. One call for a whole receipt or shopping trip. Each item is either "
        "an existing product (product_id) or a product that does not exist yet (new_product), which is "
        "created first. Amounts are in the product's stock unit. Bought items are also taken off the "
        "shopping list. The user confirms the items on a card before anything is saved.",
        obj(
            {
                "items": arr(
                    obj(
                        {
                            "product_id": INT,
                            "new_product": NEW_PRODUCT,
                            "amount": d(NUM, "In the stock unit."),
                            "total_price": d(NUM, "Price paid for this line in total, not per unit."),
                            "best_before_date": d(DATE, "Omit to use the product's default shelf life."),
                            "location_id": d(INT, "Omit for the product's default location."),
                            "note": STR,
                        },
                        ["amount"],
                    )
                ),
                "store_id": INT,
                "purchased_date": d(DATE, "Omit for today."),
            },
            ["items"],
        ),
        "Preparing purchases",
        "gated",
    ),
    Tool(
        "consume_products",
        "Take used-up amounts out of stock. Set all=true for 'we are out of X' or 'used the last X'. "
        "Set spoiled=true for things thrown away. The user confirms on a card.",
        obj(
            {
                "items": arr(
                    obj(
                        {
                            "product_id": INT,
                            "amount": d(NUM, "In the stock unit. Not needed with all=true."),
                            "all": BOOL,
                            "spoiled": BOOL,
                            "location_id": d(INT, "Only take from this location."),
                            "entry_id": d(INT, "Only take from this stock entry (ids from get_stock with product_id)."),
                        },
                        ["product_id"],
                    )
                )
            },
            ["items"],
        ),
        "Preparing stock update",
        "gated",
    ),
    Tool(
        "open_products",
        "Mark an amount of products as opened (Grocy then applies the shorter after-opening shelf life). "
        "The user confirms on a card.",
        obj({"items": arr(obj({"product_id": INT, "amount": d(NUM, "Default 1.")}, ["product_id"]))}, ["items"]),
        "Preparing stock update",
        "gated",
    ),
    Tool(
        "set_stock_amounts",
        "Inventory correction: set the true amount in stock when Grocy's number is wrong "
        "('we actually have 3 cans'). The user confirms on a card.",
        obj(
            {
                "items": arr(
                    obj(
                        {
                            "product_id": INT,
                            "new_amount": NUM,
                            "best_before_date": d(DATE, "For any amount that gets added."),
                            "location_id": INT,
                        },
                        ["product_id", "new_amount"],
                    )
                )
            },
            ["items"],
        ),
        "Preparing stock correction",
        "gated",
    ),
    Tool(
        "transfer_stock",
        "Move an amount of a product from one location to another (e.g. freezer to fridge). The user confirms.",
        obj(
            {"product_id": INT, "amount": NUM, "from_location_id": INT, "to_location_id": INT},
            ["product_id", "amount", "from_location_id", "to_location_id"],
        ),
        "Preparing move",
        "gated",
    ),
    Tool(
        "edit_stock_entry",
        "Change one existing stock entry (ids from get_stock with product_id): its amount, best before "
        "date, price per unit, location or opened state. The user confirms.",
        obj(
            {"entry_id": INT, "amount": NUM, "best_before_date": DATE, "price": NUM, "location_id": INT, "open": BOOL},
            ["entry_id"],
        ),
        "Preparing change",
        "gated",
    ),
    Tool(
        "undo_transactions",
        "Reverse earlier stock bookings by transaction id (from an earlier tool result or get_stock_log). "
        "The user confirms.",
        obj({"transaction_ids": arr(STR)}, ["transaction_ids"]),
        "Preparing undo",
        "gated",
    ),
    Tool(
        "get_spending",
        "Money spent on purchases between two dates (default: the last 30 days): total, per store, "
        "per product group and the biggest items. Only purchases that were entered with a price count.",
        obj({"from_date": DATE, "to_date": DATE}),
        "Adding up spending",
    ),
]


class Stock(Base):
    def default_best_before(self, days: Any) -> str:
        days = to_int(days) or 0
        return (self.today() + timedelta(days=days)).isoformat() if days > 0 else NEVER

    async def r_get_stock(self, inp: dict) -> Any:
        pid = to_int(inp.get("product_id"))
        if pid:
            await self.need_product(pid)
            details = await self.g.get(f"/stock/products/{pid}")
            entries = await self.g.get(f"/stock/products/{pid}/entries")
            return {
                "product_id": pid,
                "name": self.cat.product_name(pid),
                "in_stock": self.cat.amount(pid, details.get("stock_amount")),
                "opened": self.cat.amount(pid, details.get("stock_amount_opened")),
                "next_due": details.get("next_due_date"),
                "min_stock": fmt_num(details["product"].get("min_stock_amount")),
                "entries": [
                    {
                        "entry_id": e["id"],
                        "amount": fmt_num(e["amount"]),
                        "best_before": e.get("best_before_date"),
                        "location": self.cat.location_name(e.get("location_id")),
                        "opened": bool(to_int(e.get("open"))),
                        "purchased": e.get("purchased_date"),
                        "price_per_unit": e.get("price"),
                    }
                    for e in entries
                ],
            }
        rows = await self.g.get("/stock")
        loc = to_int(inp.get("location_id"))
        if loc:
            self.need_location(loc)
            here: dict[int, float] = {}
            for e in await self.g.get(f"/stock/locations/{loc}/entries"):
                here[int(e["product_id"])] = here.get(int(e["product_id"]), 0) + to_float(e["amount"])
            rows = [{**r, "amount": here[int(r["product_id"])]} for r in rows if int(r["product_id"]) in here]
        out = []
        for r in sorted(rows, key=lambda r: self.cat.product_name(r["product_id"]).lower()):
            row = {"product_id": to_int(r["product_id"]), "name": self.cat.product_name(r["product_id"]), "amount": self.cat.amount(r["product_id"], r["amount"])}
            if to_float(r.get("amount_opened")):
                row["opened"] = fmt_num(r["amount_opened"])
            if r.get("best_before_date") and not str(r["best_before_date"]).startswith("2999"):
                row["next_due"] = r["best_before_date"]
            out.append(row)
        return out or "Nothing is in stock."

    async def r_get_expiring(self, inp: dict) -> Any:
        days = to_int(inp.get("days")) or 5
        v = await self.g.get("/stock/volatile", due_soon_days=days)

        def rows(key: str) -> list[dict]:
            return [
                {
                    "product_id": to_int(r["product_id"]),
                    "name": self.cat.product_name(r["product_id"]),
                    "amount": self.cat.amount(r["product_id"], r["amount"]),
                    "best_before": r.get("best_before_date"),
                }
                for r in v.get(key) or []
            ]

        return {
            "today": self.today().isoformat(),
            f"due_within_{days}_days": rows("due_products"),
            "overdue_but_usually_still_fine": rows("overdue_products"),
            "expired": rows("expired_products"),
            "below_minimum_stock": [
                {"product_id": to_int(m["id"]), "name": m["name"], "missing": self.cat.amount(m["id"], m["amount_missing"])}
                for m in v.get("missing_products") or []
            ],
        }

    async def r_get_stock_log(self, inp: dict) -> Any:
        limit = min(to_int(inp.get("limit")) or 15, 50)
        pid = to_int(inp.get("product_id"))
        rows = await self.g.objects("stock_log", [f"product_id={pid}"] if pid else None, order="id:desc", limit=limit)
        return [
            {
                "transaction_id": r.get("transaction_id"),
                "type": r.get("transaction_type"),
                "product": self.cat.product_name(r["product_id"]),
                "amount": fmt_num(r["amount"]),
                "when": r.get("row_created_timestamp"),
                "already_undone": bool(to_int(r.get("undone"))),
            }
            for r in rows
        ] or "No bookings yet."

    async def r_get_spending(self, inp: dict) -> Any:
        end = parse_date(inp.get("to_date"), "to_date") or self.today().isoformat()
        start = parse_date(inp.get("from_date"), "from_date") or (self.today() - timedelta(days=30)).isoformat()
        rows = await self.g.objects("stock_log", ["transaction_type=purchase", "undone=0", f"purchased_date>={start}", f"purchased_date<={end}"])
        total, unpriced = 0.0, 0
        stores: dict[str, float] = {}
        groups: dict[str, float] = {}
        products: dict[str, float] = {}
        for r in rows:
            cost = to_float(r.get("price")) * to_float(r.get("amount"))
            if cost <= 0:
                unpriced += 1
                continue
            total += cost
            p = self.cat.product(r["product_id"]) or {}
            store = self.cat.stores.get(to_int(r.get("shopping_location_id")) or -1, {}).get("name", "No store given")
            group = self.cat.groups.get(to_int(p.get("product_group_id")) or -1, {}).get("name", "No group")
            name = self.cat.product_name(r["product_id"])
            stores[store] = stores.get(store, 0) + cost
            groups[group] = groups.get(group, 0) + cost
            products[name] = products.get(name, 0) + cost

        def top(data: dict[str, float], n: int = 50) -> dict[str, str]:
            return {k: self.cat.money(v) for k, v in sorted(data.items(), key=lambda kv: -kv[1])[:n]}

        return {"from": start, "to": end, "total": self.cat.money(total), "by_store": top(stores), "by_product_group": top(groups),
                "biggest_items": top(products, 10), "purchases_without_a_price": unpriced}

    async def p_add_purchases(self, inp: dict) -> list[dict]:
        store = to_int(inp.get("store_id"))
        if store and store not in self.cat.stores:
            raise ToolError(f"There is no store with id {store}.")
        purchased = parse_date(inp.get("purchased_date"), "purchased_date")
        out = []
        for it in self.items(inp):
            amount = self.need_amount(it.get("amount"))
            best = parse_date(it.get("best_before_date"), "best_before_date")
            loc = self.need_location(it["location_id"]) if it.get("location_id") else None
            total = to_float(it.get("total_price")) if it.get("total_price") is not None else None
            new = None
            if it.get("product_id"):
                p = await self.need_product(it["product_id"])
                pid, name = int(p["id"]), p["name"]
                unit = self.cat.unit_name(p.get("qu_id_stock"), amount)
                best = best or self.default_best_before(p.get("default_best_before_days"))
                where = self.cat.location_name(loc or p.get("location_id"))
            elif isinstance(it.get("new_product"), dict):
                new = self.check_new_product(it["new_product"])
                pid, name = None, new["name"]
                unit = self.cat.unit_name(new["qu_id_stock"], amount)
                best = best or self.default_best_before(new["default_best_before_days"])
                where = self.cat.location_name(loc or new["location_id"])
            else:
                raise ToolError("Each item needs product_id or new_product.")
            parts = [f"+{fmt_num(amount)} {unit}".strip()]
            if total:
                parts.append(self.cat.money(total))
            if not best.startswith("2999"):
                parts.append(f"best before {nice_date(best)}")
            if where:
                parts.append(where)
            out.append(
                action(
                    "purchase", "new" if new else "add", name, " · ".join(parts),
                    product_id=pid, new_product=new, amount=amount,
                    price=round(total / amount, 4) if total else None,
                    best_before_date=best, location_id=loc, store_id=store,
                    purchased_date=purchased, note=it.get("note") or None,
                )
            )
        return out

    async def p_consume_products(self, inp: dict) -> list[dict]:
        out = []
        for it in self.items(inp):
            p = await self.need_product(it.get("product_id"))
            pid = int(p["id"])
            in_stock = await self.stock_amount(pid)
            if in_stock <= 0:
                raise ToolError(f"{p['name']} is not in stock according to Grocy, so nothing can be taken out. Tell the user, or leave it out.")
            everything = bool(it.get("all"))
            amount = in_stock if everything else self.need_amount(it.get("amount"))
            note = ""
            if amount > in_stock:
                amount, note, everything = in_stock, f" (only {self.cat.amount(pid, in_stock)} in stock)", True
            spoiled = bool(it.get("spoiled"))
            verb = "Throw away" if spoiled else "Use"
            detail = f"{verb} all: {self.cat.amount(pid, amount)}{note}" if everything else f"{verb} {self.cat.amount(pid, amount)} of {fmt_num(in_stock)}"
            loc = self.need_location(it["location_id"]) if it.get("location_id") else None
            stock_entry = None
            if it.get("entry_id"):
                entry = await self.g.get(f"/stock/entry/{to_int(it['entry_id'])}")
                if not entry or to_int(entry.get("product_id")) != pid:
                    raise ToolError(f"Stock entry {it['entry_id']} does not belong to {p['name']}. Use an entry id from get_stock.")
                if amount > to_float(entry["amount"]):
                    raise ToolError(f"That stock entry only holds {self.cat.amount(pid, entry['amount'])}.")
                stock_entry = entry["stock_id"]
            out.append(action("consume", "remove", p["name"], detail, product_id=pid, amount=amount, spoiled=spoiled, location_id=loc, stock_entry_id=stock_entry))
        return out

    async def p_open_products(self, inp: dict) -> list[dict]:
        out = []
        for it in self.items(inp):
            p = await self.need_product(it.get("product_id"))
            amount = self.need_amount(it.get("amount", 1))
            if await self.stock_amount(int(p["id"])) <= 0:
                raise ToolError(f"{p['name']} is not in stock according to Grocy, so it cannot be marked as opened.")
            out.append(action("open", "open", p["name"], f"Mark {self.cat.amount(p['id'], amount)} as opened", product_id=int(p["id"]), amount=amount))
        return out

    async def p_set_stock_amounts(self, inp: dict) -> list[dict]:
        out = []
        for it in self.items(inp):
            p = await self.need_product(it.get("product_id"))
            pid = int(p["id"])
            new_amount = to_float(it.get("new_amount"))
            if new_amount < 0:
                raise ToolError("new_amount cannot be negative.")
            current = await self.stock_amount(pid)
            if new_amount == current:
                raise ToolError(f"{p['name']} is already at {self.cat.amount(pid, current)}; nothing to correct.")
            best = parse_date(it.get("best_before_date"), "best_before_date") or self.default_best_before(p.get("default_best_before_days"))
            loc = self.need_location(it["location_id"]) if it.get("location_id") else None
            out.append(
                action("inventory", "edit", p["name"], f"Set stock to {self.cat.amount(pid, new_amount)} (now {fmt_num(current)})",
                       product_id=pid, new_amount=new_amount, best_before_date=best, location_id=loc)
            )
        return out

    async def p_transfer_stock(self, inp: dict) -> list[dict]:
        p = await self.need_product(inp.get("product_id"))
        amount = self.need_amount(inp.get("amount"))
        src, dst = self.need_location(inp.get("from_location_id")), self.need_location(inp.get("to_location_id"))
        return [
            action("transfer", "edit", p["name"], f"Move {self.cat.amount(p['id'], amount)} from {self.cat.location_name(src)} to {self.cat.location_name(dst)}",
                   product_id=int(p["id"]), amount=amount, location_id_from=src, location_id_to=dst)
        ]

    async def p_edit_stock_entry(self, inp: dict) -> list[dict]:
        entry_id = to_int(inp.get("entry_id"))
        entry = await self.g.get(f"/stock/entry/{entry_id}")
        if not entry:
            raise ToolError(f"There is no stock entry with id {entry_id}.")
        pid = entry["product_id"]
        body = {
            "amount": to_float(entry["amount"]),
            "best_before_date": entry.get("best_before_date"),
            "price": entry.get("price"),
            "open": bool(to_int(entry.get("open"))),
            "location_id": to_int(entry.get("location_id")),
            "shopping_location_id": to_int(entry.get("shopping_location_id")),
            "purchased_date": entry.get("purchased_date"),
        }
        changes = []
        if inp.get("amount") is not None:
            body["amount"] = self.need_amount(inp["amount"])
            changes.append(f"amount {self.cat.amount(pid, body['amount'])}")
        if inp.get("best_before_date"):
            body["best_before_date"] = parse_date(inp["best_before_date"], "best_before_date")
            changes.append(f"best before {nice_date(body['best_before_date'])}")
        if inp.get("price") is not None:
            body["price"] = to_float(inp["price"])
            changes.append(f"price {self.cat.money(body['price'])}")
        if inp.get("location_id"):
            body["location_id"] = self.need_location(inp["location_id"])
            changes.append(f"location {self.cat.location_name(body['location_id'])}")
        if inp.get("open") is not None:
            body["open"] = bool(inp["open"])
            changes.append("opened" if body["open"] else "not opened")
        if not changes:
            raise ToolError("No changes were given.")
        return [action("edit_entry", "edit", self.cat.product_name(pid), "Change to: " + ", ".join(changes), entry_id=entry_id, body=body)]

    async def p_undo_transactions(self, inp: dict) -> list[dict]:
        out = []
        for tid in inp.get("transaction_ids") or []:
            rows = await self.g.get(f"/stock/transactions/{tid}")
            if not rows:
                raise ToolError(f"There is no transaction {tid}.")
            if all(to_int(r.get("undone")) for r in rows):
                raise ToolError(f"Transaction {tid} was already undone.")
            first = rows[0]
            out.append(
                action("undo", "undo", self.cat.product_name(first["product_id"]),
                       f"Undo {str(first.get('transaction_type', 'booking')).replace('-', ' ')} of {self.cat.amount(first['product_id'], abs(sum(to_float(r['amount']) for r in rows)))}",
                       transaction_id=str(tid))
            )
        return out

    async def x_purchase(self, product_id, new_product, amount, price, best_before_date, location_id, store_id, purchased_date, note) -> dict:
        extra = {}
        if new_product:
            product_id = await self.g.create("products", new_product)
            await self.cat.refresh(force=True)
            extra = {"created_product_id": product_id}
        body = {"amount": amount, "transaction_type": "purchase", "best_before_date": best_before_date}
        for key, value in (("price", price), ("location_id", location_id), ("shopping_location_id", store_id), ("purchased_date", purchased_date), ("note", signed(note))):
            if value is not None:
                body[key] = value
        rows = await self.g.post(f"/stock/products/{product_id}/add", body)
        try:
            await self.g.post("/stock/shoppinglist/remove-product", {"product_id": product_id, "product_amount": amount})
        except GrocyError:
            pass
        return self.booked(rows, f"Added {self.cat.amount(product_id, amount)} {self.cat.product_name(product_id)}", product_id=product_id, **extra)

    async def x_consume(self, product_id, amount, spoiled, location_id, stock_entry_id=None) -> dict:
        body = {"amount": amount, "transaction_type": "consume", "spoiled": spoiled}
        if location_id:
            body["location_id"] = location_id
        if stock_entry_id:
            body["stock_entry_id"] = stock_entry_id
        rows = await self.g.post(f"/stock/products/{product_id}/consume", body)
        left = await self.stock_amount(product_id)
        return self.booked(rows, f"Took {self.cat.amount(product_id, amount)} {self.cat.product_name(product_id)} out of stock; {self.cat.amount(product_id, left)} left", product_id=product_id)

    async def x_open(self, product_id, amount) -> dict:
        rows = await self.g.post(f"/stock/products/{product_id}/open", {"amount": amount})
        return self.booked(rows, f"Marked {self.cat.amount(product_id, amount)} {self.cat.product_name(product_id)} as opened")

    async def x_inventory(self, product_id, new_amount, best_before_date, location_id) -> dict:
        body = {"new_amount": new_amount, "best_before_date": best_before_date}
        if signed(None):
            body["note"] = signed(None)
        if location_id:
            body["location_id"] = location_id
        rows = await self.g.post(f"/stock/products/{product_id}/inventory", body)
        return self.booked(rows, f"{self.cat.product_name(product_id)} stock set to {self.cat.amount(product_id, new_amount)}")

    async def x_transfer(self, product_id, amount, location_id_from, location_id_to) -> dict:
        rows = await self.g.post(f"/stock/products/{product_id}/transfer", {"amount": amount, "location_id_from": location_id_from, "location_id_to": location_id_to})
        return self.booked(rows, f"Moved {self.cat.amount(product_id, amount)} {self.cat.product_name(product_id)} to {self.cat.location_name(location_id_to)}")

    async def x_edit_entry(self, entry_id, body) -> dict:
        await self.g.put(f"/stock/entry/{entry_id}", body)
        return {"summary": f"Stock entry {entry_id} updated"}

    async def x_undo(self, transaction_id) -> dict:
        await self.g.post(f"/stock/transactions/{transaction_id}/undo")
        return {"summary": f"Transaction {transaction_id} undone"}
