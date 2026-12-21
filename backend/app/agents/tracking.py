"""Records each LangGraph node as a workflow step the UI can show."""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from langgraph.errors import GraphInterrupt
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.enums import StepStatus
from app.models.workflow import WorkflowStep

NodeResult = tuple[dict[str, Any], dict[str, Any]]
NodeFn = Callable[[dict[str, Any]], Awaitable[NodeResult]]


async def _set_step(run_id: uuid.UUID, node: str, **values: Any) -> None:
    async with get_sessionmaker()() as session:
        step = await session.scalar(
            select(WorkflowStep).where(WorkflowStep.run_id == run_id, WorkflowStep.node == node)
        )
        if step is None:
            return
        for key, value in values.items():
            setattr(step, key, value)
        await session.commit()


def tracked(node: str, fn: NodeFn) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
    """Wrap a node: mark it running, then done / waiting / skipped / failed."""

    async def wrapper(state: dict[str, Any]) -> dict[str, Any]:
        run_id = uuid.UUID(state["run_id"])
        started = time.perf_counter()
        await _set_step(run_id, node, status=StepStatus.RUNNING, started_at=datetime.now(UTC))
        try:
            update, output = await fn(state)
        except GraphInterrupt as interrupt:
            value = interrupt.args[0][0].value if interrupt.args and interrupt.args[0] else {}
            await _set_step(
                run_id,
                node,
                status=StepStatus.WAITING,
                output={"waiting": value},
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        except Exception as exc:
            await _set_step(
                run_id,
                node,
                status=StepStatus.FAILED,
                finished_at=datetime.now(UTC),
                duration_ms=int((time.perf_counter() - started) * 1000),
                output={"error": f"{type(exc).__name__}: {exc}"[:500]},
            )
            raise
        await _set_step(
            run_id,
            node,
            status=StepStatus.SKIPPED if output.get("skipped") else StepStatus.DONE,
            finished_at=datetime.now(UTC),
            duration_ms=int((time.perf_counter() - started) * 1000),
            output=output,
        )
        return update

    return wrapper
