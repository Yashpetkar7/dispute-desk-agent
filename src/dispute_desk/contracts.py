"""Contract checks: what a function needs (requires) and what it promises (ensures).

The rules these checks enforce are listed in INVARIANTS.md. The checks are plain
`if` tests, not `assert`, so they still run when Python is started with -O.

  require(cond, msg)  the caller broke the function's precondition (bad input)
  ensure(cond, msg)   the function broke its own promise (a bug in our code)

Both raise ContractViolation. Tools exposed over MCP turn a ContractViolation into
a refusal the agent can read, and it is written to the audit log.
"""

from __future__ import annotations


class ContractViolation(ValueError):
    """A requires/ensures check failed. `kind` is 'requires' or 'ensures'."""

    def __init__(self, kind: str, message: str):
        super().__init__(f"{kind}: {message}")
        self.kind = kind


def require(condition: object, message: str) -> None:
    if not condition:
        raise ContractViolation("requires", message)


def ensure(condition: object, message: str) -> None:
    if not condition:
        raise ContractViolation("ensures", message)
