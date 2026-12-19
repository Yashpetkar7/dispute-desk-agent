"""Shared wiring: wraps service methods as MCP tools with tier tags and an audit trail."""

from __future__ import annotations

import argparse
import functools
import json
import sqlite3
from pathlib import Path
from typing import Callable

try:  # MCP Python SDK v2
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - SDK v1 fallback
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore
from mcp.types import ToolAnnotations

from ..config import DEFAULT_DB
from ..contracts import ContractViolation
from .db import audit, connect
from .services import GATED, READ, REVERSIBLE, Refused

TIER_NOTE = {
    READ: "[tier: read] Looks only; changes nothing.",
    REVERSIBLE: "[tier: reversible] Changes something that can be undone.",
    GATED: "[tier: gated] Moves money or files with a scheme. Needs an approval a named analyst granted; "
           "the agent cannot grant it.",
}


def add_tools(server: MCPServer, conn: sqlite3.Connection, server_name: str,
              tools: list[tuple[str, str, Callable, str]]) -> None:
    """tools: (name, tier, bound method, description)."""
    for name, tier, fn, desc in tools:
        server.tool(
            name=name,
            description=f"{TIER_NOTE[tier]} {desc}",
            annotations=ToolAnnotations(read_only_hint=tier == READ, destructive_hint=tier == GATED,
                                        idempotent_hint=tier == READ, open_world_hint=False),
        )(_audited(conn, server_name, name, tier, fn))


def _audited(conn, server_name, tool, tier, fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            result = fn(*args, **kwargs)
        except (Refused, ContractViolation) as e:  # a guardrail or a contract check said no
            conn.rollback()
            audit(conn, server_name, tool, tier, kwargs, f"refused: {e}")
            return {"refused": True, "reason": str(e)}
        audit(conn, server_name, tool, tier, kwargs, "ok: " + json.dumps(result, default=str, ensure_ascii=False)[:300])
        return result
    return wrapper


def run_main(build: Callable[[sqlite3.Connection], MCPServer], argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=str(DEFAULT_DB), help="SQLite file made by `dispute-desk generate`")
    a = p.parse_args(argv)
    if not Path(a.db).exists():
        raise SystemExit(f"{a.db} not found. Run `dispute-desk generate` first.")
    build(connect(a.db)).run()  # stdio
