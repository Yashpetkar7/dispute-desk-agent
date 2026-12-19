"""The agent's hands: MCP clients for the three mock bank systems.

The agent talks to core banking, the card processor and case management over the
Model Context Protocol, the same way any MCP client would. Here the servers run
in-process (MCP's in-memory transport) on one SQLite file, so a run needs no
extra processes.

Guardrail: the agent's tool belt never includes a gated tool (filing a dispute or
crediting money). Those are only reachable through `AnalystActions`, which runs a
gated tool only after `get_approval` shows a named analyst approved that exact
request.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

from mcp import Client

from ..mcp_servers import card_processor, case_management, core_banking

SERVERS = {"core_banking": core_banking, "card_processor": card_processor, "case_management": case_management}
GATED_TOOLS = {"file_dispute", "issue_provisional_credit"}
# The only tools the agent's runbook may call. A new tool on a server does not become usable by the agent
# until it is added here on purpose (INVARIANTS.md, rule 4).
AGENT_TOOLS = frozenset({
    "get_message", "find_customer", "get_customer", "search_transactions", "get_transaction",
    "find_open_cases", "compute_deadlines", "compute_dispute_amount", "friendly_fraud_check",
    "open_case", "link_message", "add_note", "block_card", "request_contact_change", "set_priority",
    "request_approval", "escalate", "close_case", "draft_letter", "get_case", "get_approval",
})


class ToolRefused(Exception):
    pass


@dataclass
class TraceStep:
    step: str
    server: str | None = None
    tool: str | None = None
    args: dict | None = None
    result: object = None
    ms: int = 0
    tier: str | None = None

    def to_dict(self) -> dict:
        res = self.result
        text = json.dumps(res, ensure_ascii=False, default=str)
        if len(text) > 600:
            res = text[:600] + "…"
        return {"step": self.step, "server": self.server, "tool": self.tool, "args": self.args, "result": res,
                "ms": self.ms, "tier": self.tier, "ok": self.step == "tool"}


@dataclass
class Trace:
    steps: list[TraceStep] = field(default_factory=list)

    def note(self, step: str, result: object = None) -> None:
        self.steps.append(TraceStep(step=step, result=result))

    def tools_called(self) -> list[str]:
        return [s.tool for s in self.steps if s.tool]


class BankTools:
    """Open MCP sessions to the three servers; `call` one tool and record it in the trace."""

    def __init__(self, conn: sqlite3.Connection, allow_gated: bool = False):
        self.conn = conn
        self.allow_gated = allow_gated
        self._stack: AsyncExitStack | None = None
        self.clients: dict[str, Client] = {}
        self.tool_tiers: dict[str, tuple[str, str]] = {}  # tool -> (server, tier)
        self.trace = Trace()

    async def __aenter__(self) -> "BankTools":
        self._stack = AsyncExitStack()
        for name, mod in SERVERS.items():
            client = await self._stack.enter_async_context(Client(mod.build_server(self.conn)))
            self.clients[name] = client
            for t in (await client.list_tools()).tools:
                tier = t.description.split("]", 1)[0].removeprefix("[tier: ")
                self.tool_tiers[t.name] = (name, tier)
        return self

    async def __aexit__(self, *exc) -> None:
        if self._stack:
            await self._stack.aclose()

    def new_trace(self) -> Trace:
        self.trace = Trace()
        return self.trace

    def allowed(self) -> frozenset[str]:
        return AGENT_TOOLS | GATED_TOOLS if self.allow_gated else AGENT_TOOLS

    def available(self) -> list[str]:
        return [t for t, (_, tier) in self.tool_tiers.items()
                if t in self.allowed() and (self.allow_gated or tier != "gated")]

    async def call(self, tool: str, **args) -> object:
        """requires: the tool exists, is on the agent's allow-list, and is not gated unless this belt was
                     opened for analyst-approved actions
           ensures:  the call is recorded in the trace, whatever the outcome"""
        if tool not in self.tool_tiers:
            self.trace.steps.append(TraceStep("refused", None, tool, args, "no such tool", 0, None))
            raise ToolRefused(f"no tool {tool}")
        server, tier = self.tool_tiers[tool]
        if tier == "gated" and not self.allow_gated:
            self.trace.steps.append(TraceStep("refused", server, tool, args, "gated tool is not in the agent's tool belt", 0, tier))
            raise ToolRefused(f"{tool} moves money or files with a scheme; only an approved analyst action can run it")
        if tool not in self.allowed():
            self.trace.steps.append(TraceStep("refused", server, tool, args, "not on the agent's allow-list", 0, tier))
            raise ToolRefused(f"{tool} is not one of the tools the agent may use")
        args = {k: v for k, v in args.items() if v is not None}
        t0 = time.perf_counter()
        r = await self.clients[server].call_tool(tool, args)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.is_error:
            text = " ".join(getattr(c, "text", "") for c in r.content)
            self.trace.steps.append(TraceStep("tool_error", server, tool, args, text[:300], ms, tier))
            raise ToolRefused(f"{tool} failed: {text[:300]}")
        if r.structured_content is not None:
            sc = r.structured_content
            out = sc.get("result", sc) if isinstance(sc, dict) else sc
        else:
            out = json.loads(r.content[0].text) if r.content else None
        self.trace.steps.append(TraceStep("tool", server, tool, args, out, ms, tier))
        return out


class AnalystActions:
    """Runs gated tools only for requests a named analyst approved (used by `agent resume`)."""

    def __init__(self, tools: BankTools):
        if not tools.allow_gated:
            raise ValueError("AnalystActions needs a BankTools opened with allow_gated=True")
        self.tools = tools

    async def carry_out(self, case_id: str) -> list[dict]:
        case = await self.tools.call("get_case", case_id=case_id)
        if isinstance(case, dict) and case.get("refused"):
            raise ToolRefused(case["reason"])
        done = []
        for a in case["approvals"]:
            if a["used"]:
                continue
            ap = await self.tools.call("get_approval", approval_id=a["approval_id"])
            if ap["status"] != "approved" or not ap.get("decided_by"):
                done.append({"approval_id": a["approval_id"], "skipped": f"status {ap['status']}"})
                continue
            tool = "file_dispute" if a["action"] == "file_dispute" else "issue_provisional_credit"
            res = await self.tools.call(tool, case_id=case_id, approval_id=a["approval_id"])
            done.append({"approval_id": a["approval_id"], "tool": tool, "result": res,
                         "approved_by": ap["decided_by"]})
        return done
