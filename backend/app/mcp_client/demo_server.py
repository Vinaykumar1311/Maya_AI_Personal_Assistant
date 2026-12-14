"""A small local MCP server used as the built-in MCP example.

Run it through the client, not by hand:
    python -m app.mcp_client.demo_server

Tools: current time, safe arithmetic, word statistics.
"""

from __future__ import annotations

import ast
import math
import operator
from datetime import datetime
from typing import Any

from mcp.server.fastmcp import FastMCP

server = FastMCP("maya-tools")

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {"sqrt": math.sqrt, "abs": abs, "round": round, "log": math.log}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval(node.operand))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and len(node.args) == 1
    ):
        return _FUNCTIONS[node.func.id](_eval(node.args[0]))
    raise ValueError("Only arithmetic with numbers is allowed.")


@server.tool()
def get_current_time() -> str:
    """Return the current local date and time."""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@server.tool()
def calculate(expression: str) -> str:
    """Evaluate a short arithmetic expression, for example (12 * 3) + 4."""
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval(tree)
    except Exception:
        return "That expression could not be calculated. Use numbers and + - * / ( )."
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


@server.tool()
def word_stats(text: str) -> dict[str, Any]:
    """Count words, characters and the most frequent word in a text."""
    words = [item.strip(".,;:!?\"'()").lower() for item in (text or "").split()]
    words = [item for item in words if item]
    counts: dict[str, int] = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    top = max(counts.items(), key=lambda item: item[1]) if counts else ("", 0)
    return {
        "words": len(words),
        "characters": len(text or ""),
        "most_common": {"word": top[0], "count": top[1]},
    }


if __name__ == "__main__":
    server.run()
