"""The tools Claude gets: thin wrappers over Grocy's REST API, one module per area.

Read tools run straight away. Every write tool is first turned into a list of
small "actions" (plan), each with a human-readable title the user sees. Gated
tools wait for the user to confirm those actions in the UI; the others run
immediately. Either way the same `execute` runs one action against Grocy.

A tool named X is a `Tool(...)` entry in its area's TOOLS list plus methods on that area's
class: `r_X` for a read, or `p_X` (plan) and the `x_<op>` its actions name (execute).
"""
from __future__ import annotations

from . import household, products, recipes, shopping, stock, widgets
from .base import Tool, ToolError, action

TOOLS: list[Tool] = [*products.TOOLS, *stock.TOOLS, *shopping.TOOLS, *recipes.TOOLS, *household.TOOLS, *widgets.TOOLS]
BY_NAME = {t.name: t for t in TOOLS}


class Toolbox(products.Products, stock.Stock, shopping.Shopping, recipes.Recipes, household.Household, widgets.Widgets):
    builtin = BY_NAME


__all__ = ["BY_NAME", "TOOLS", "Tool", "ToolError", "Toolbox", "action"]
