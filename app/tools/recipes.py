"""Recipes and the meal plan."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..grocy import GrocyError, fmt_num, to_float, to_int
from .base import BOOL, Base, DATE, INT, NUM, STR, Tool, ToolError, action, arr, cap, d, nice_date, obj, parse_date, strip_html


INGREDIENTS = arr(
    obj(
        {
            "product_id": INT,
            "amount": d(NUM, "In the product's stock unit."),
            "note": STR,
            "variable_amount": d(STR, "Free text shown instead of the amount, e.g. 'a pinch'."),
            "only_check_any_in_stock": d(BOOL, "True for staples like salt or oil: any amount in stock counts as enough."),
            "group": d(STR, "Optional heading, e.g. 'For the sauce'."),
        },
        ["product_id", "amount"],
    )
)


def recipe_html(instructions: str) -> str:
    return "".join(f"<p>{line}</p>" for line in instructions.replace("<", "&lt;").splitlines() if line.strip())


TOOLS: list[Tool] = [
    Tool(
        "get_recipes",
        "Recipes saved in Grocy with whether current stock covers them. With recipe_id: the ingredients "
        "(and how much of each is missing) and instructions.",
        obj({"recipe_id": INT}),
        "Looking at recipes",
        feature="FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "consume_recipe",
        "Take all ingredients of a saved recipe out of stock (it was cooked). The user confirms.",
        obj({"recipe_id": INT, "servings": d(NUM, "How many servings were cooked. Default: the recipe's own.")}, ["recipe_id"]),
        "Preparing stock update",
        "gated",
        "FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "add_recipe_missing_to_shopping_list",
        "Put the ingredients a saved recipe is missing on the shopping list. Runs immediately.",
        obj({"recipe_id": INT}, ["recipe_id"]),
        "Updating the shopping list",
        "auto",
        "FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "create_recipe",
        "Save a new recipe with ingredients linked to products. The user confirms.",
        obj(
            {
                "name": STR,
                "instructions": d(STR, "Plain text, one step per line."),
                "servings": d(INT, "Default 1."),
                "ingredients": INGREDIENTS,
            },
            ["name", "ingredients"],
        ),
        "Preparing recipe",
        "gated",
        "FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "update_recipe",
        "Edit a saved recipe: rename it, change the instructions or servings, and add, change or "
        "remove ingredients. Each given ingredient is matched by product: one already in the recipe "
        "is changed, a new one is added, the others stay as they are. remove_product_ids takes "
        "ingredients out. The user confirms.",
        obj(
            {
                "recipe_id": INT,
                "name": STR,
                "instructions": d(STR, "Plain text, one step per line."),
                "servings": INT,
                "ingredients": INGREDIENTS,
                "remove_product_ids": {"type": "array", "items": INT, "description": "Products to take out of the ingredient list."},
            },
            ["recipe_id"],
        ),
        "Preparing recipe change",
        "gated",
        "FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "delete_recipe",
        "Delete a saved recipe for good, with its ingredient list. Only when the user clearly asks to "
        "delete it. The user confirms.",
        obj({"recipe_id": INT}, ["recipe_id"]),
        "Preparing to delete recipe",
        "gated",
        "FEATURE_FLAG_RECIPES",
    ),
    Tool(
        "get_meal_plan",
        "Meal plan entries (with entry ids) between two dates (default: today and the next 7 days).",
        obj({"from_date": DATE, "to_date": DATE}),
        "Looking at the meal plan",
        feature="FEATURE_FLAG_RECIPES_MEALPLAN",
    ),
    Tool(
        "add_meal_plan_entry",
        "Plan a meal for a day: a saved recipe, a product, or a free-text note. Runs immediately.",
        obj({"day": DATE, "recipe_id": INT, "product_id": INT, "note": STR, "servings": d(NUM, "Default 1."),
             "section_id": d(INT, "Meal plan section such as breakfast or dinner (get_master_data meal_plan_sections).")}, ["day"]),
        "Updating the meal plan",
        "auto",
        "FEATURE_FLAG_RECIPES_MEALPLAN",
    ),
    Tool(
        "update_meal_plan_entry",
        "Change a meal plan entry: move it to another day or section, change servings or the note, or "
        "mark it done. Runs immediately.",
        obj({"entry_id": INT, "day": DATE, "servings": NUM, "section_id": INT, "note": STR, "done": BOOL}, ["entry_id"]),
        "Updating the meal plan",
        "auto",
        "FEATURE_FLAG_RECIPES_MEALPLAN",
    ),
    Tool(
        "remove_meal_plan_entries",
        "Take entries off the meal plan by entry id (from get_meal_plan). The user confirms.",
        obj({"entry_ids": arr(INT)}, ["entry_ids"]),
        "Preparing meal plan change",
        "gated",
        "FEATURE_FLAG_RECIPES_MEALPLAN",
    ),
]


class Recipes(Base):
    async def r_get_recipes(self, inp: dict) -> Any:
        rid = to_int(inp.get("recipe_id"))
        if rid:
            recipe = await self.recipe(rid)
            positions = await self.g.objects("recipes_pos", [f"recipe_id={rid}"])
            try:
                resolved = {to_int(r["product_id"]): r for r in await self.g.objects("recipes_pos_resolved", [f"recipe_id={rid}"])}
            except GrocyError:
                resolved = {}

            def missing(p: dict) -> str | None:
                amount = to_float(resolved.get(to_int(p["product_id"]), {}).get("missing_amount"))
                return self.cat.amount(p["product_id"], amount) if amount > 0 else None

            return {
                "recipe_id": rid,
                "name": recipe["name"],
                "servings": recipe.get("base_servings"),
                "instructions": strip_html(recipe.get("description")),
                "ingredients": [
                    {k: v for k, v in {
                        "product_id": to_int(p["product_id"]), "name": self.cat.product_name(p["product_id"]),
                        "amount": to_float(p["amount"]), "unit": self.cat.unit_name(p.get("qu_id"), p["amount"]),
                        "note": p.get("note") or None, "variable_amount": p.get("variable_amount") or None,
                        "only_check_any_in_stock": bool(to_int(p.get("only_check_single_unit_in_stock"))) or None,
                        "group": p.get("ingredient_group") or None, "missing": missing(p),
                    }.items() if v is not None}
                    for p in positions
                ],
            }
        recipes = await self.g.objects("recipes", ["type=normal"], order="name")
        fulfil = {to_int(f["recipe_id"]): f for f in await self.g.get("/recipes/fulfillment")}
        return [
            {
                "recipe_id": to_int(r["id"]),
                "name": r["name"],
                "can_cook_now": bool(to_int(fulfil.get(int(r["id"]), {}).get("need_fulfilled"))),
                "missing_ingredients": to_int(fulfil.get(int(r["id"]), {}).get("missing_products_count")) or 0,
            }
            for r in recipes
        ] or "No recipes are saved in Grocy."

    async def sections(self) -> dict[int, str]:
        return {to_int(r["id"]): r["name"] for r in await self.g.objects("meal_plan_sections") if r.get("name")}

    async def meal_title(self, r: dict) -> str:
        if r.get("type") == "recipe" and r.get("recipe_id"):
            try:
                return (await self.g.get(f"/objects/recipes/{r['recipe_id']}"))["name"]
            except GrocyError:
                return "recipe"
        if r.get("type") == "product":
            return self.cat.product_name(r.get("product_id"))
        return r.get("note") or "note"

    async def r_get_meal_plan(self, inp: dict) -> Any:
        start = parse_date(inp.get("from_date"), "from_date") or self.today().isoformat()
        end = parse_date(inp.get("to_date"), "to_date") or (self.today() + timedelta(days=7)).isoformat()
        rows = await self.g.objects("meal_plan", [f"day>={start}", f"day<={end}"], order="day")
        sections = await self.sections()
        out = []
        for r in rows:
            row = {"entry_id": to_int(r["id"]), "day": r["day"], "type": r.get("type"), "what": await self.meal_title(r)}
            if r.get("type") == "recipe":
                row["recipe_id"], row["servings"] = to_int(r.get("recipe_id")), to_float(r.get("recipe_servings"))
            if sections.get(to_int(r.get("section_id")) or -1):
                row["section"] = sections[to_int(r["section_id"])]
            if to_int(r.get("done")):
                row["done"] = True
            out.append(row)
        return out or "Nothing is planned in that period."

    async def recipe(self, recipe_id: Any) -> dict:
        try:
            recipe = await self.g.get(f"/objects/recipes/{to_int(recipe_id)}")
        except GrocyError:
            recipe = None
        if not recipe:
            raise ToolError(f"There is no recipe with id {recipe_id}.")
        return recipe

    async def p_consume_recipe(self, inp: dict) -> list[dict]:
        recipe = await self.recipe(inp.get("recipe_id"))
        positions = await self.g.objects("recipes_pos", [f"recipe_id={recipe['id']}"])
        if not positions:
            raise ToolError("That recipe has no ingredients, so there is nothing to take out of stock.")
        names = ", ".join(self.cat.product_name(p["product_id"]) for p in positions[:12])
        servings = to_float(inp.get("servings")) or None
        if servings is not None and servings <= 0:
            raise ToolError("servings must be greater than 0.")
        portion = f" for {fmt_num(servings)} servings" if servings else ""
        return [action("recipe_consume", "remove", recipe["name"], f"Use up its ingredients{portion}: {names}", recipe_id=int(recipe["id"]), servings=servings)]

    async def p_add_recipe_missing_to_shopping_list(self, inp: dict) -> list[dict]:
        recipe = await self.recipe(inp.get("recipe_id"))
        return [action("recipe_to_list", "list", recipe["name"], "Missing ingredients added to the list", recipe_id=int(recipe["id"]))]

    async def ingredients(self, raw: Any) -> list[dict]:
        out = []
        for ing in raw or []:
            if not isinstance(ing, dict):
                raise ToolError("ingredients must be a list of objects.")
            p = await self.need_product(ing.get("product_id"))
            row = {"product_id": int(p["id"]), "amount": self.need_amount(ing.get("amount")), "qu_id": to_int(p.get("qu_id_stock")),
                   "note": ing.get("note") or None, "variable_amount": ing.get("variable_amount") or None,
                   "ingredient_group": ing.get("group") or None}
            if ing.get("only_check_any_in_stock") is not None:
                row["only_check_single_unit_in_stock"] = 1 if ing["only_check_any_in_stock"] else 0
            out.append(row)
        return out

    def ingredient_text(self, ingredients: list[dict]) -> str:
        return ", ".join(f"{i.get('variable_amount') or self.cat.amount(i['product_id'], i['amount'])} {self.cat.product_name(i['product_id'])}" for i in ingredients[:14])

    async def p_create_recipe(self, inp: dict) -> list[dict]:
        name = str(inp.get("name", "")).strip()
        if not name:
            raise ToolError("The recipe needs a name.")
        if any(str(r["name"]).strip().lower() == name.lower() for r in await self.g.objects("recipes", ["type=normal"])):
            raise ToolError(f"A recipe named {name!r} already exists. Use update_recipe to change it.")
        ingredients = await self.ingredients(inp.get("ingredients"))
        if not ingredients:
            raise ToolError("The recipe needs at least one ingredient.")
        return [action("create_recipe", "new", name, self.ingredient_text(ingredients), name=name, instructions=str(inp.get("instructions") or ""), servings=to_int(inp.get("servings")) or 1, ingredients=ingredients)]

    async def p_update_recipe(self, inp: dict) -> list[dict]:
        recipe = await self.recipe(inp.get("recipe_id"))
        fields, changes = {}, []
        if inp.get("name") and str(inp["name"]).strip() != recipe["name"]:
            fields["name"] = str(inp["name"]).strip()
            changes.append(f"rename to {fields['name']}")
        if inp.get("instructions") is not None:
            fields["description"] = recipe_html(str(inp["instructions"]))
            changes.append("new instructions")
        if inp.get("servings"):
            fields["base_servings"] = to_int(inp["servings"])
            changes.append(f"{fields['base_servings']} servings")
        # Each given ingredient either changes the row for that product or is added as a new row.
        current = {to_int(r["product_id"]): to_int(r["id"]) for r in await self.g.objects("recipes_pos", [f"recipe_id={recipe['id']}"])}
        changed, added = [], []
        for ing in await self.ingredients(inp.get("ingredients")):
            if ing["product_id"] in current:
                changed.append({"row_id": current[ing["product_id"]], **ing})
            else:
                added.append(ing)
        removed = []
        for pid in inp.get("remove_product_ids") or []:
            if to_int(pid) not in current:
                raise ToolError(f"{self.cat.product_name(pid)} is not an ingredient of this recipe.")
            if any(i["product_id"] == to_int(pid) for i in changed):
                raise ToolError("The same product is in both ingredients and remove_product_ids.")
            removed.append(current[to_int(pid)])
        if removed and len(removed) == len(current) and not added:
            raise ToolError("That would leave the recipe with no ingredients.")
        if changed:
            changes.append("change " + self.ingredient_text(changed))
        if added:
            changes.append("add " + self.ingredient_text(added))
        if removed:
            changes.append("remove " + ", ".join(self.cat.product_name(pid) for pid, row in current.items() if row in removed))
        if not changes:
            raise ToolError("No changes were given.")
        return [action("update_recipe", "edit", recipe["name"], cap("; ".join(changes)), recipe_id=int(recipe["id"]), fields=fields, changed=changed, added=added, removed=removed)]

    async def p_delete_recipe(self, inp: dict) -> list[dict]:
        recipe = await self.recipe(inp.get("recipe_id"))
        planned = await self.g.objects("meal_plan", [f"recipe_id={recipe['id']}", f"day>={self.today().isoformat()}"])
        if planned:
            days = ", ".join(nice_date(r["day"]) for r in planned[:5])
            raise ToolError(f"{recipe['name']} is still on the meal plan ({days}). Take it off the plan first, or tell the user.")
        positions = [to_int(r["id"]) for r in await self.g.objects("recipes_pos", [f"recipe_id={recipe['id']}"])]
        return [action("delete_recipe", "remove", recipe["name"], f"Delete this recipe and its {len(positions)} ingredients for good", recipe_id=int(recipe["id"]), positions=positions)]

    async def p_remove_meal_plan_entries(self, inp: dict) -> list[dict]:
        out = []
        for entry_id in inp.get("entry_ids") or []:
            row = await self.need_row("meal_plan", entry_id, "meal plan entry")
            out.append(action("delete_row", "remove", await self.meal_title(row), f"Take off the plan for {nice_date(row['day'])}", entity="meal_plan", row_id=to_int(row["id"]), summary="Meal plan entry removed"))
        return out

    async def need_section(self, section_id: Any) -> tuple[int, str]:
        sections = await self.sections()
        if to_int(section_id) not in sections:
            raise ToolError(f"There is no meal plan section with id {section_id}. Known: {sections}")
        return to_int(section_id), sections[to_int(section_id)]

    async def p_add_meal_plan_entry(self, inp: dict) -> list[dict]:
        day = parse_date(inp.get("day"), "day")
        if not day:
            raise ToolError("day is required.")
        servings = to_float(inp.get("servings")) or 1
        if inp.get("recipe_id"):
            recipe = await self.recipe(inp["recipe_id"])
            title, body = recipe["name"], {"type": "recipe", "recipe_id": int(recipe["id"]), "recipe_servings": servings}
        elif inp.get("product_id"):
            p = await self.need_product(inp["product_id"])
            title, body = p["name"], {"type": "product", "product_id": int(p["id"]), "product_amount": servings, "product_qu_id": to_int(p.get("qu_id_stock"))}
        elif inp.get("note"):
            title, body = str(inp["note"]), {"type": "note", "note": str(inp["note"])}
        else:
            raise ToolError("Give recipe_id, product_id or note.")
        detail = f"Planned for {nice_date(day)}"
        if inp.get("section_id"):
            body["section_id"], section = await self.need_section(inp["section_id"])
            detail += f" · {section}"
        return [action("meal_plan_add", "list", title, detail, body={**body, "day": day})]

    async def p_update_meal_plan_entry(self, inp: dict) -> list[dict]:
        row = await self.need_row("meal_plan", inp.get("entry_id"), "meal plan entry")
        body, changes = {}, []
        if inp.get("day"):
            body["day"] = parse_date(inp["day"], "day")
            changes.append(f"moved to {nice_date(body['day'])}")
        if inp.get("servings") is not None:
            amount = self.need_amount(inp["servings"], "servings")
            body["product_amount" if row.get("type") == "product" else "recipe_servings"] = amount
            changes.append(f"{fmt_num(amount)} servings")
        if inp.get("section_id"):
            body["section_id"], section = await self.need_section(inp["section_id"])
            changes.append(section)
        if inp.get("note") is not None:
            if row.get("type") != "note":
                raise ToolError("Only free-text entries have a note.")
            body["note"] = str(inp["note"])
            changes.append(f"now: {body['note']}")
        if inp.get("done") is not None:
            body["done"] = 1 if inp["done"] else 0
            changes.append("done" if inp["done"] else "not done")
        if not body:
            raise ToolError("No changes were given.")
        return [action("update_row", "list", await self.meal_title(row), cap(", ".join(changes)), entity="meal_plan", row_id=to_int(row["id"]), body=body, summary="Meal plan entry updated")]

    async def x_delete_recipe(self, recipe_id, positions) -> dict:
        for row_id in positions:
            await self.g.request("DELETE", f"/objects/recipes_pos/{row_id}")
        await self.g.request("DELETE", f"/objects/recipes/{recipe_id}")
        return {"summary": "Recipe deleted"}

    async def x_update_recipe(self, recipe_id, fields, changed, added, removed=()) -> dict:
        for row_id in removed:
            await self.g.request("DELETE", f"/objects/recipes_pos/{row_id}")
        if fields:
            await self.g.put(f"/objects/recipes/{recipe_id}", fields)
        for ing in changed:
            await self.g.put(f"/objects/recipes_pos/{ing['row_id']}", {k: v for k, v in ing.items() if k != "row_id" and v is not None})
        for ing in added:
            await self.g.create("recipes_pos", {"recipe_id": recipe_id, **{k: v for k, v in ing.items() if v is not None}})
        return {"summary": "Recipe updated"}

    async def x_recipe_consume(self, recipe_id, servings=None) -> dict:
        if servings:
            await self.g.put(f"/objects/recipes/{recipe_id}", {"desired_servings": servings})
        await self.g.post(f"/recipes/{recipe_id}/consume")
        return {"summary": "Recipe ingredients taken out of stock"}

    async def x_recipe_to_list(self, recipe_id) -> dict:
        await self.g.post(f"/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist")
        return {"summary": "Missing ingredients are on the shopping list"}

    async def x_create_recipe(self, name, instructions, servings, ingredients) -> dict:
        rid = await self.g.create("recipes", {"name": name, "description": recipe_html(instructions), "base_servings": servings, "desired_servings": servings})
        for ing in ingredients:
            await self.g.create("recipes_pos", {"recipe_id": rid, **{k: v for k, v in ing.items() if v is not None}})
        return {"summary": f"Saved recipe {name}", "created_recipe_id": rid}

    async def x_meal_plan_add(self, body) -> dict:
        await self.g.create("meal_plan", body)
        return {"summary": f"Meal planned for {body['day']}"}
