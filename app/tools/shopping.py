"""Shopping lists."""
from __future__ import annotations

from typing import Any

from ..grocy import fmt_num, to_int
from .base import BOOL, Base, INT, NUM, STR, Tool, ToolError, action, arr, cap, d, obj


TOOLS: list[Tool] = [
    Tool(
        "get_shopping_list",
        "Items on the shopping lists with their item ids, amounts, notes and done state.",
        obj({"list_id": d(INT, "Omit to read every list.")}),
        "Reading the shopping list",
    ),
    Tool(
        "add_to_shopping_list",
        "Add items to a shopping list. Use product_id for known products, or note alone for free-text "
        "items that are not products. Runs immediately, no confirmation.",
        obj(
            {
                "items": arr(obj({"product_id": INT, "amount": d(NUM, "Default 1."), "note": STR})),
                "list_id": d(INT, "Default 1."),
            },
            ["items"],
        ),
        "Updating the shopping list",
        "auto",
    ),
    Tool(
        "remove_from_shopping_list",
        "Remove items from the shopping list by item id (from get_shopping_list). Runs immediately.",
        obj({"item_ids": arr(INT)}, ["item_ids"]),
        "Updating the shopping list",
        "auto",
    ),
    Tool(
        "update_shopping_list_item",
        "Change the amount or note of a shopping list item, tick it off / untick it, or move it to another list. Runs immediately.",
        obj({"item_id": INT, "amount": NUM, "note": STR, "done": BOOL, "list_id": d(INT, "Move the item to this list.")}, ["item_id"]),
        "Updating the shopping list",
        "auto",
    ),
    Tool(
        "add_low_stock_to_shopping_list",
        "Put every product that is below its minimum stock on the shopping list, optionally also the "
        "overdue and expired ones (to replace them). Runs immediately.",
        obj({"list_id": d(INT, "Default 1."), "also_overdue": BOOL, "also_expired": BOOL}),
        "Updating the shopping list",
        "auto",
    ),
    Tool(
        "clear_shopping_list",
        "Remove all items (or with done_only just the ticked ones) from a shopping list. The user confirms.",
        obj({"list_id": d(INT, "Default 1."), "done_only": BOOL}),
        "Preparing to clear the list",
        "gated",
    ),
]


class Shopping(Base):
    async def r_get_shopping_list(self, inp: dict) -> Any:
        list_id = to_int(inp.get("list_id"))
        if list_id and list_id not in self.cat.lists:
            raise ToolError(f"There is no shopping list with id {list_id}.")
        rows = await self.g.objects("shopping_list", [f"shopping_list_id={list_id}"] if list_id else None)
        out = []
        for r in rows:
            pid = to_int(r.get("product_id"))
            out.append(
                {
                    "list": self.cat.lists.get(to_int(r.get("shopping_list_id")) or -1, {}).get("name"),
                    "item_id": to_int(r["id"]),
                    "product_id": pid,
                    "name": self.cat.product_name(pid) if pid else (r.get("note") or "(empty)"),
                    "amount": self.cat.amount(pid, r["amount"]) if pid else fmt_num(r["amount"]),
                    "note": r.get("note") if pid else None,
                    "done": bool(to_int(r.get("done"))),
                }
            )
        return out or ("That shopping list is empty." if list_id else "The shopping lists are empty.")

    def need_list(self, list_id: Any) -> int:
        lid = to_int(list_id) or 1
        if self.cat.lists and lid not in self.cat.lists:
            raise ToolError(f"There is no shopping list with id {list_id}.")
        return lid

    def list_suffix(self, list_id: int) -> str:
        """Name the list on the card when the household has more than one."""
        return f" · {self.cat.lists[list_id]['name']}" if len(self.cat.lists) > 1 and list_id in self.cat.lists else ""

    async def p_add_to_shopping_list(self, inp: dict) -> list[dict]:
        list_id = self.need_list(inp.get("list_id"))
        where = self.list_suffix(list_id)
        out = []
        for it in self.items(inp):
            amount = self.need_amount(it.get("amount", 1))
            note = (it.get("note") or "").strip() or None
            if it.get("product_id"):
                p = await self.need_product(it["product_id"])
                detail = self.cat.amount(p["id"], amount) + (f" · {note}" if note else "") + where
                out.append(action("list_add", "list", p["name"], detail, product_id=int(p["id"]), amount=amount, note=note, list_id=list_id))
            elif note:
                out.append(action("list_add", "list", note, ((fmt_num(amount) if amount != 1 else "") + where).removeprefix(" · "), product_id=None, amount=amount, note=note, list_id=list_id))
            else:
                raise ToolError("Each item needs product_id or note.")
        return out

    async def list_item(self, item_id: Any) -> tuple[dict, str]:
        rows = await self.g.objects("shopping_list", [f"id={to_int(item_id)}"])
        if not rows:
            raise ToolError(f"There is no shopping list item with id {item_id}. Call get_shopping_list for current ids.")
        row = rows[0]
        return row, self.cat.product_name(row["product_id"]) if row.get("product_id") else (row.get("note") or "item")

    async def p_remove_from_shopping_list(self, inp: dict) -> list[dict]:
        out = []
        for item_id in inp.get("item_ids") or []:
            row, name = await self.list_item(item_id)
            out.append(action("list_remove", "list", name, "Removed from the list", item_id=int(row["id"])))
        return out

    async def p_update_shopping_list_item(self, inp: dict) -> list[dict]:
        row, name = await self.list_item(inp.get("item_id"))
        body, changes = {}, []
        if inp.get("amount") is not None:
            body["amount"] = self.need_amount(inp["amount"])
            changes.append(f"amount {fmt_num(body['amount'])}")
        if inp.get("note") is not None:
            body["note"] = str(inp["note"])
            changes.append(f"note: {body['note']}")
        if inp.get("done") is not None:
            body["done"] = 1 if inp["done"] else 0
            changes.append("ticked off" if inp["done"] else "unticked")
        if inp.get("list_id"):
            body["shopping_list_id"] = self.need_list(inp["list_id"])
            changes.append(f"moved to {self.cat.lists[body['shopping_list_id']]['name']}")
        if not body:
            raise ToolError("No changes were given.")
        return [action("list_update", "list", name, cap(", ".join(changes)), item_id=int(row["id"]), body=body)]

    async def p_add_low_stock_to_shopping_list(self, inp: dict) -> list[dict]:
        v = await self.g.get("/stock/volatile")
        overdue, expired = bool(inp.get("also_overdue")), bool(inp.get("also_expired"))
        names = [m["name"] for m in v.get("missing_products") or []]
        if overdue:
            names += [self.cat.product_name(r["product_id"]) for r in v.get("overdue_products") or []]
        if expired:
            names += [self.cat.product_name(r["product_id"]) for r in v.get("expired_products") or []]
        if not names:
            raise ToolError("Nothing is below its minimum stock" + (" or past its date" if overdue or expired else "") + "; nothing to add.")
        list_id = self.need_list(inp.get("list_id"))
        return [action("list_add_missing", "list", "Products to restock", ", ".join(dict.fromkeys(names[:15])) + self.list_suffix(list_id),
                       list_id=list_id, overdue=overdue, expired=expired)]

    async def p_clear_shopping_list(self, inp: dict) -> list[dict]:
        list_id = self.need_list(inp.get("list_id"))
        done_only = bool(inp.get("done_only"))
        rows = await self.g.objects("shopping_list", [f"shopping_list_id={list_id}"])
        count = len([r for r in rows if to_int(r.get("done"))] if done_only else rows)
        if not count:
            raise ToolError("There is nothing to remove from that list.")
        what = "ticked-off items" if done_only else "items"
        return [action("list_clear", "remove", self.cat.lists.get(list_id, {}).get("name") or "Shopping list", f"Remove {'the' if done_only else 'all'} {count} {what}", list_id=list_id, done_only=done_only)]

    async def x_list_add(self, product_id, amount, note, list_id) -> dict:
        if product_id:
            body = {"product_id": product_id, "list_id": list_id, "product_amount": amount}
            if note:
                body["note"] = note
            await self.g.post("/stock/shoppinglist/add-product", body)
            return {"summary": f"{self.cat.product_name(product_id)} is on the shopping list"}
        await self.g.create("shopping_list", {"note": note, "amount": amount, "shopping_list_id": list_id})
        return {"summary": f"{note} is on the shopping list"}

    async def x_list_remove(self, item_id) -> dict:
        await self.g.request("DELETE", f"/objects/shopping_list/{item_id}")
        return {"summary": f"Shopping list item {item_id} removed"}

    async def x_list_update(self, item_id, body) -> dict:
        await self.g.put(f"/objects/shopping_list/{item_id}", body)
        return {"summary": f"Shopping list item {item_id} updated"}

    async def x_list_add_missing(self, list_id, overdue=False, expired=False) -> dict:
        await self.g.post("/stock/shoppinglist/add-missing-products", {"list_id": list_id})
        if overdue:
            await self.g.post("/stock/shoppinglist/add-overdue-products", {"list_id": list_id})
        if expired:
            await self.g.post("/stock/shoppinglist/add-expired-products", {"list_id": list_id})
        return {"summary": "Those products are on the shopping list"}

    async def x_list_clear(self, list_id, done_only) -> dict:
        await self.g.post("/stock/shoppinglist/clear", {"list_id": list_id, "done_only": done_only})
        return {"summary": "Shopping list cleared"}
