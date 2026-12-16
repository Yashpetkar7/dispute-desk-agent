"""Run the agent over the inbox, or carry out analyst-approved steps afterwards."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from ..config import INDEX_DIR
from ..mcp_servers.db import connect
from .agent import AgentResult, DisputeAgent
from .citations import Citations
from .models import ChatModel
from .tools import AnalystActions, BankTools


async def run_inbox(db_path: Path, model: ChatModel | None, message_ids: list[str] | None = None,
                    limit: int | None = None, index_dir: Path = INDEX_DIR, reword_letters: bool = False,
                    on_result=None) -> list[AgentResult]:
    """Handle messages in the order they were received (so follow-ups find the first report's case)."""
    conn = connect(db_path)
    cites = Citations(index_dir)
    results = []
    async with BankTools(conn) as tools:
        agent = DisputeAgent(tools, cites, model, reword_letters=reword_letters)
        if message_ids is None:
            rows = conn.execute("SELECT message_id FROM inbox WHERE status='new' ORDER BY received_at, message_id")
            message_ids = [r["message_id"] for r in rows]
        for mid in message_ids[:limit] if limit else message_ids:
            res = await agent.handle(mid)
            results.append(res)
            if on_result:
                on_result(res)
    conn.close()
    return results


async def resume_case(db_path: Path, case_id: str) -> list[dict]:
    """After a named analyst approved a request in the CLI, carry out exactly that request."""
    conn = connect(db_path)
    async with BankTools(conn, allow_gated=True) as tools:
        done = await AnalystActions(tools).carry_out(case_id)
    conn.close()
    return done


def write_jsonl(results: list[AgentResult], path: Path, with_trace: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r.to_dict() if with_trace else r.summary(), ensure_ascii=False, default=str) + "\n")


def run(db_path: Path, model: ChatModel | None, **kw) -> list[AgentResult]:
    return asyncio.run(run_inbox(db_path, model, **kw))
