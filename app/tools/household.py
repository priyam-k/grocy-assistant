"""Chores, tasks, batteries and the calendar."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..grocy import to_float, to_int
from .base import BOOL, Base, DATE, INT, STR, Tool, ToolError, action, arr, cap, d, nice_date, obj, parse_date, strip_html


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


CHORE_FIELDS = {
    "name": STR,
    "description": STR,
    "schedule": {"type": "string", "enum": ["manually", "daily", "weekly", "monthly", "yearly"],
                 "description": "manually = no schedule. daily/weekly/monthly/yearly repeat every `every` days/weeks/months/years."},
    "every": d(INT, "Repeat interval, default 1 (e.g. schedule=daily, every=3 is every 3 days)."),
    "weekdays": {"type": "array", "items": {"type": "string", "enum": WEEKDAYS}, "description": "Weekly schedules: which days."},
    "day_of_month": d(INT, "Monthly schedules: 1-31."),
    "start_date": DATE,
    "assignment": {"type": "string", "enum": ["no-assignment", "who-least-did-first", "random", "in-alphabetical-order"]},
    "assigned_user_ids": {"type": "array", "items": INT, "description": "People who take turns (ids from get_master_data users)."},
}


TOOLS: list[Tool] = [
    Tool(
        "get_chores",
        "Household chores with schedule, who is next and when each is next due. With chore_id: its "
        "details and recent times it was done (with execution ids for undo_chore).",
        obj({"chore_id": INT}),
        "Looking at chores",
        feature="FEATURE_FLAG_CHORES",
    ),
    Tool(
        "track_chore",
        "Record that a chore was done (now, or on done_on), or skipped this time. Runs immediately.",
        obj({"chore_id": INT, "done_on": d(DATE, "Omit for now."), "skipped": BOOL,
             "done_by_user_id": d(INT, "Who did it, if not the person writing (get_master_data users).")}, ["chore_id"]),
        "Recording chore",
        "auto",
        "FEATURE_FLAG_CHORES",
    ),
    Tool(
        "undo_chore",
        "Undo a recorded chore execution by execution id (from track_chore's result or get_chores with chore_id). Runs immediately.",
        obj({"execution_id": INT}, ["execution_id"]),
        "Recording chore",
        "auto",
        "FEATURE_FLAG_CHORES",
    ),
    Tool(
        "create_chore",
        "Set up a new recurring chore. The user confirms.",
        obj(CHORE_FIELDS, ["name", "schedule"]),
        "Preparing chore",
        "gated",
        "FEATURE_FLAG_CHORES",
    ),
    Tool(
        "update_chore",
        "Edit a chore: name, description, schedule or who does it. active=false retires it. Only the given fields change. The user confirms.",
        obj({"chore_id": INT, **CHORE_FIELDS, "active": BOOL}, ["chore_id"]),
        "Preparing chore change",
        "gated",
        "FEATURE_FLAG_CHORES",
    ),
    Tool(
        "get_tasks",
        "To-do tasks with due date, category and who they are assigned to. Open ones by default.",
        obj({"include_done": d(BOOL, "Also list recently completed tasks.")}),
        "Looking at tasks",
        feature="FEATURE_FLAG_TASKS",
    ),
    Tool(
        "add_task",
        "Add a to-do task. Runs immediately.",
        obj({"name": STR, "due_date": DATE, "description": STR, "category_id": INT,
             "assigned_to_user_id": d(INT, "From get_master_data users.")}, ["name"]),
        "Adding task",
        "auto",
        "FEATURE_FLAG_TASKS",
    ),
    Tool(
        "update_task",
        "Change a task's name, due date (empty string clears it), description, category or assignee. Runs immediately.",
        obj({"task_id": INT, "name": STR, "due_date": STR, "description": STR, "category_id": INT, "assigned_to_user_id": INT}, ["task_id"]),
        "Updating task",
        "auto",
        "FEATURE_FLAG_TASKS",
    ),
    Tool(
        "reopen_task",
        "Mark a completed task as not done again. Runs immediately.",
        obj({"task_id": INT}, ["task_id"]),
        "Updating task",
        "auto",
        "FEATURE_FLAG_TASKS",
    ),
    Tool(
        "complete_task",
        "Mark a task as done. Runs immediately.",
        obj({"task_id": INT}, ["task_id"]),
        "Completing task",
        "auto",
        "FEATURE_FLAG_TASKS",
    ),
    Tool(
        "remove_tasks",
        "Delete tasks that are no longer wanted (for finished ones use complete_task). The user confirms.",
        obj({"task_ids": arr(INT)}, ["task_ids"]),
        "Preparing to remove tasks",
        "gated",
        "FEATURE_FLAG_TASKS",
    ),
    Tool(
        "get_calendar",
        "Everything with a date between two days (default: today and the next 14 days): products "
        "reaching their due date, planned meals, chores, tasks and battery charges.",
        obj({"from_date": DATE, "to_date": DATE}),
        "Looking at the calendar",
    ),
    Tool("get_batteries", "Rechargeable batteries with last and next charge.", obj({}), "Looking at batteries", feature="FEATURE_FLAG_BATTERIES"),
    Tool(
        "charge_battery",
        "Record that a battery was charged (now, or on charged_on). Runs immediately.",
        obj({"battery_id": INT, "charged_on": DATE}, ["battery_id"]),
        "Recording charge",
        "auto",
        "FEATURE_FLAG_BATTERIES",
    ),
]


class Household(Base):
    @staticmethod
    def chore_schedule(c: dict) -> str:
        kind, every = c.get("period_type") or "manually", to_int(c.get("period_interval")) or 1
        if kind == "manually":
            return "no schedule"
        unit = {"hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}.get(kind, kind)
        text = f"every {unit}" if every == 1 else f"every {every} {unit}s"
        if kind == "weekly" and c.get("period_config"):
            text += " on " + ", ".join(str(c["period_config"]).split(","))
        if kind == "monthly" and to_int(c.get("period_days")):
            text += f" on day {to_int(c['period_days'])}"
        return text

    async def r_get_chores(self, inp: dict) -> Any:
        users = await self.users()
        cid = to_int(inp.get("chore_id"))
        if cid:
            chore = await self.need_row("chores", cid, "chore")
            log = await self.g.objects("chores_log", [f"chore_id={cid}"], order="id:desc", limit=10)
            return {
                "chore_id": cid, "name": chore["name"], "description": strip_html(chore.get("description")),
                "schedule": self.chore_schedule(chore), "active": to_int(chore.get("active", 1)) != 0,
                "assignment": chore.get("assignment_type"),
                "recent": [
                    {"execution_id": to_int(r["id"]), "when": r.get("tracked_time"), "by": users.get(to_int(r.get("done_by_user_id")) or -1),
                     "skipped": bool(to_int(r.get("skipped"))), "undone": bool(to_int(r.get("undone")))}
                    for r in log
                ],
            }
        defs = {to_int(c["id"]): c for c in await self.g.objects("chores")}
        return [
            {
                "chore_id": to_int(c["chore_id"]), "name": c["chore_name"],
                "schedule": self.chore_schedule(defs.get(to_int(c["chore_id"]), {})),
                "next_due": c.get("next_estimated_execution_time"), "last_done": c.get("last_tracked_time"),
                "next_person": users.get(to_int(c.get("next_execution_assigned_to_user_id")) or -1),
            }
            for c in await self.g.get("/chores")
        ] or "No chores are set up."

    async def r_get_tasks(self, inp: dict) -> Any:
        users = await self.users()
        categories = {to_int(c["id"]): c["name"] for c in await self.g.objects("task_categories")}

        def row(t: dict) -> dict:
            out = {"task_id": to_int(t["id"]), "name": t["name"], "due_date": t.get("due_date") or None}
            if strip_html(t.get("description")):
                out["description"] = strip_html(t.get("description"))
            if categories.get(to_int(t.get("category_id")) or -1):
                out["category"] = categories[to_int(t["category_id"])]
            if users.get(to_int(t.get("assigned_to_user_id")) or -1):
                out["assigned_to"] = users[to_int(t["assigned_to_user_id"])]
            return out

        open_tasks = [row(t) for t in await self.g.get("/tasks")]
        if not inp.get("include_done"):
            return open_tasks or "No open tasks."
        done = await self.g.objects("tasks", ["done=1"], order="done_timestamp:desc", limit=20)
        return {"open": open_tasks, "recently_completed": [{**row(t), "completed": t.get("done_timestamp")} for t in done]}

    async def r_get_batteries(self, inp: dict) -> Any:
        return [
            {"battery_id": to_int(b["battery_id"]), "name": (b.get("battery") or {}).get("name"), "used_in": (b.get("battery") or {}).get("used_in"),
             "last_charged": b.get("last_tracked_time"), "next_charge": b.get("next_estimated_charge_time")}
            for b in await self.g.get("/batteries")
        ] or "No batteries are set up."

    async def r_get_calendar(self, inp: dict) -> Any:
        start = parse_date(inp.get("from_date"), "from_date") or self.today().isoformat()
        end = parse_date(inp.get("to_date"), "to_date") or (self.today() + timedelta(days=14)).isoformat()

        def inside(value: Any) -> bool:
            return bool(value) and start <= str(value)[:10] <= end

        due: dict[tuple[str, int], float] = {}
        for e in await self.g.objects("stock", [f"best_before_date>={start}", f"best_before_date<={end}"]):
            key = (e["best_before_date"][:10], to_int(e["product_id"]))
            due[key] = due.get(key, 0) + to_float(e["amount"])
        out: dict[str, Any] = {
            "from": start, "to": end,
            "products_due": [{"day": day, "product": self.cat.product_name(pid), "amount": self.cat.amount(pid, amount)} for (day, pid), amount in sorted(due.items())],
        }
        if self.cat.feature("FEATURE_FLAG_RECIPES_MEALPLAN") and self.cat.feature("FEATURE_FLAG_RECIPES"):
            meals = await self.r_get_meal_plan({"from_date": start, "to_date": end})
            out["meals"] = meals if isinstance(meals, list) else []
        if self.cat.feature("FEATURE_FLAG_TASKS"):
            tasks = [{"day": str(t["due_date"])[:10], "task_id": to_int(t["id"]), "name": t["name"]} for t in await self.g.get("/tasks") if t.get("due_date")]
            out["tasks"] = [t for t in tasks if start <= t["day"] <= end]
            out["tasks_overdue"] = [t for t in tasks if t["day"] < start]
        if self.cat.feature("FEATURE_FLAG_CHORES"):
            out["chores"] = [{"day": str(c["next_estimated_execution_time"])[:10], "chore_id": to_int(c["chore_id"]), "name": c["chore_name"]}
                             for c in await self.g.get("/chores") if c.get("next_estimated_execution_time") and str(c["next_estimated_execution_time"])[:10] <= end]
        if self.cat.feature("FEATURE_FLAG_BATTERIES"):
            out["battery_charges"] = [{"day": str(b["next_estimated_charge_time"])[:10], "name": (b.get("battery") or {}).get("name")}
                                      for b in await self.g.get("/batteries") if inside(b.get("next_estimated_charge_time"))]
        return out

    async def p_remove_tasks(self, inp: dict) -> list[dict]:
        out = []
        for task_id in inp.get("task_ids") or []:
            task = await self.need_row("tasks", task_id, "task")
            out.append(action("delete_row", "remove", task["name"], "Delete this task", entity="tasks", row_id=to_int(task["id"]), summary="Task deleted"))
        return out

    async def chore(self, chore_id: Any) -> dict:
        return await self.need_row("chores", chore_id, "chore")

    async def p_track_chore(self, inp: dict) -> list[dict]:
        chore = await self.chore(inp.get("chore_id"))
        body: dict[str, Any] = {}
        detail = "Marked as done"
        if inp.get("skipped"):
            body["skipped"], detail = True, "Skipped this time"
        when = parse_date(inp.get("done_on"), "done_on")
        if when:
            body["tracked_time"] = f"{when} 12:00:00"
            detail += f" on {nice_date(when)}"
        if inp.get("done_by_user_id"):
            body["done_by"], who = await self.need_user(inp["done_by_user_id"])
            detail += f" by {who}"
        return [action("chore_track", "list", chore["name"], detail, chore_id=int(chore["id"]), body=body)]

    async def p_undo_chore(self, inp: dict) -> list[dict]:
        row = await self.need_row("chores_log", inp.get("execution_id"), "chore execution")
        if to_int(row.get("undone")):
            raise ToolError("That execution was already undone.")
        chore = await self.chore(row["chore_id"])
        return [action("chore_undo", "undo", chore["name"], f"Undo: done {str(row.get('tracked_time'))[:10]}", execution_id=to_int(row["id"]))]

    async def chore_fields(self, inp: dict) -> tuple[dict, list[str]]:
        body: dict[str, Any] = {}
        changes: list[str] = []
        if inp.get("description") is not None:
            body["description"] = str(inp["description"])
            changes.append("description")
        schedule = inp.get("schedule")
        if schedule is not None:
            if schedule not in ("manually", "daily", "weekly", "monthly", "yearly"):
                raise ToolError("schedule must be manually, daily, weekly, monthly or yearly.")
            body["period_type"] = schedule
        if inp.get("every") is not None:
            body["period_interval"] = max(1, to_int(inp["every"]) or 1)
        if inp.get("weekdays") is not None:
            days = [str(x).lower() for x in inp["weekdays"]]
            if not days or any(x not in WEEKDAYS for x in days):
                raise ToolError("weekdays must be English weekday names.")
            body["period_config"] = ",".join(x for x in WEEKDAYS if x in days)
        if inp.get("day_of_month") is not None:
            if not 1 <= (to_int(inp["day_of_month"]) or 0) <= 31:
                raise ToolError("day_of_month must be between 1 and 31.")
            body["period_days"] = to_int(inp["day_of_month"])
        if schedule == "weekly" and "period_config" not in body:
            raise ToolError("A weekly chore needs weekdays.")
        if schedule == "monthly" and "period_days" not in body:
            raise ToolError("A monthly chore needs day_of_month.")
        if body.keys() & {"period_type", "period_interval", "period_config", "period_days"}:
            changes.append(self.chore_schedule(body) if schedule else "schedule details")
        if inp.get("start_date"):
            body["start_date"] = parse_date(inp["start_date"], "start_date") + " 00:00:00"
            changes.append(f"starting {nice_date(body['start_date'][:10])}")
        if inp.get("assignment") is not None:
            if inp["assignment"] not in ("no-assignment", "who-least-did-first", "random", "in-alphabetical-order"):
                raise ToolError("Unknown assignment.")
            body["assignment_type"] = inp["assignment"]
            changes.append({"no-assignment": "nobody assigned", "who-least-did-first": "whoever did it least goes next", "random": "random person", "in-alphabetical-order": "taking turns"}[inp["assignment"]])
        if inp.get("assigned_user_ids") is not None:
            people = [await self.need_user(u) for u in inp["assigned_user_ids"]]
            body["assignment_config"] = ",".join(str(i) for i, _ in people)
            changes.append("for " + ", ".join(n for _, n in people))
        return body, changes

    async def p_create_chore(self, inp: dict) -> list[dict]:
        name = str(inp.get("name", "")).strip()
        if not name:
            raise ToolError("The chore needs a name.")
        await self.master_clash("chores", name)
        body, changes = await self.chore_fields(inp)
        if "period_type" not in body:
            raise ToolError("schedule is required.")
        body = {"name": name, "period_interval": 1, "track_date_only": 1, "assignment_type": "no-assignment", **body}
        if body.get("assignment_config") and body["assignment_type"] == "no-assignment":
            body["assignment_type"] = "who-least-did-first"
        return [action("create_row", "new", name, "New chore: " + ", ".join(c for c in changes if c != "description"), entity="chores", body=body, summary=f"Chore {name} created")]

    async def p_update_chore(self, inp: dict) -> list[dict]:
        chore = await self.chore(inp.get("chore_id"))
        body, changes = await self.chore_fields(inp)
        name = str(inp.get("name") or "").strip()
        if name and name != chore["name"]:
            await self.master_clash("chores", name, int(chore["id"]))
            body["name"] = name
            changes.insert(0, f"rename to {name}")
        if inp.get("active") is not None:
            body["active"] = 1 if inp["active"] else 0
            changes.append("active again" if inp["active"] else "retired")
        if not body:
            raise ToolError("No changes were given.")
        return [action("update_row", "edit", chore["name"], cap(", ".join(changes)), entity="chores", row_id=int(chore["id"]), body=body, summary=f"Chore {chore['name']} updated")]

    async def task_extras(self, inp: dict) -> tuple[dict, list[str]]:
        body: dict[str, Any] = {}
        changes: list[str] = []
        if inp.get("category_id"):
            category = await self.need_row("task_categories", inp["category_id"], "task category")
            body["category_id"] = to_int(category["id"])
            changes.append(category["name"])
        if inp.get("assigned_to_user_id"):
            body["assigned_to_user_id"], who = await self.need_user(inp["assigned_to_user_id"])
            changes.append(f"for {who}")
        return body, changes

    async def p_add_task(self, inp: dict) -> list[dict]:
        name = str(inp.get("name", "")).strip()
        if not name:
            raise ToolError("The task needs a name.")
        due = parse_date(inp.get("due_date"), "due_date")
        extra, notes = await self.task_extras(inp)
        body = {"name": name, "description": str(inp.get("description") or ""), **({"due_date": due} if due else {}), **extra}
        return [action("task_add", "list", name, " · ".join([f"Task added{', due ' + nice_date(due) if due else ''}", *notes]), body=body)]

    async def p_update_task(self, inp: dict) -> list[dict]:
        task = await self.need_row("tasks", inp.get("task_id"), "task")
        body, changes = await self.task_extras(inp)
        if inp.get("name") and str(inp["name"]).strip() != task["name"]:
            body["name"] = str(inp["name"]).strip()
            changes.insert(0, f"renamed to {body['name']}")
        if inp.get("due_date") is not None:
            body["due_date"] = parse_date(inp["due_date"], "due_date")
            changes.append(f"due {nice_date(body['due_date'])}" if body["due_date"] else "no due date")
        if inp.get("description") is not None:
            body["description"] = str(inp["description"])
            changes.append("new description")
        if not body:
            raise ToolError("No changes were given.")
        return [action("update_row", "list", task["name"], cap(", ".join(changes)), entity="tasks", row_id=to_int(task["id"]), body=body, summary="Task updated")]

    async def p_complete_task(self, inp: dict) -> list[dict]:
        task = await self.need_row("tasks", inp.get("task_id"), "task")
        if to_int(task.get("done")):
            raise ToolError("That task is already completed.")
        return [action("task_complete", "list", task["name"], "Task completed", task_id=to_int(task["id"]))]

    async def p_reopen_task(self, inp: dict) -> list[dict]:
        task = await self.need_row("tasks", inp.get("task_id"), "task")
        if not to_int(task.get("done")):
            raise ToolError("That task is still open.")
        return [action("task_reopen", "undo", task["name"], "Open again", task_id=to_int(task["id"]))]

    async def p_charge_battery(self, inp: dict) -> list[dict]:
        battery = await self.need_row("batteries", inp.get("battery_id"), "battery")
        when = parse_date(inp.get("charged_on"), "charged_on")
        return [action("battery_charge", "list", battery["name"], f"Charged{' on ' + nice_date(when) if when else ''}", battery_id=to_int(battery["id"]), body={"tracked_time": f"{when} 12:00:00"} if when else {})]

    async def x_chore_track(self, chore_id, body=None) -> dict:
        row = await self.g.post(f"/chores/{chore_id}/execute", body or {})
        execution = row.get("id") if isinstance(row, dict) else None
        return {"summary": "Chore recorded", **({"execution_id": execution} if execution else {})}

    async def x_chore_undo(self, execution_id) -> dict:
        await self.g.post(f"/chores/executions/{execution_id}/undo")
        return {"summary": "Chore execution undone"}

    async def x_task_reopen(self, task_id) -> dict:
        await self.g.post(f"/tasks/{task_id}/undo")
        return {"summary": "Task is open again"}

    async def x_battery_charge(self, battery_id, body) -> dict:
        await self.g.post(f"/batteries/{battery_id}/charge", body)
        return {"summary": "Battery charge recorded"}

    async def x_task_add(self, body) -> dict:
        tid = await self.g.create("tasks", body)
        return {"summary": f"Task added: {body['name']}", "created_task_id": tid}

    async def x_task_complete(self, task_id) -> dict:
        await self.g.post(f"/tasks/{task_id}/complete")
        return {"summary": "Task completed"}
