"""Starts, resumes and recovers LangGraph workflow runs (Postgres checkpoints)."""

from __future__ import annotations

import asyncio
import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import credential_monitor, enrollment_followup
from app.agents.definitions import WORKFLOWS
from app.core import enums as app_enums
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.enums import RunStatus, StepStatus, WorkflowName
from app.core.logging import log
from app.models.workflow import WorkflowRun, WorkflowStep
from app.services import audit
from app.services.audit import Actor
from app.services.reviews import open_tasks_for_run

BUILDERS = {
    WorkflowName.CREDENTIAL_MONITOR: credential_monitor.build,
    WorkflowName.ENROLLMENT_FOLLOWUP: enrollment_followup.build,
}
ACTIVE = (RunStatus.RUNNING, RunStatus.WAITING_FOR_CALLS)


def checkpoint_serializer() -> JsonPlusSerializer:
    """Allow only our own enums (plus LangGraph's safe types) in checkpoint state."""
    ours = [
        value
        for value in vars(app_enums).values()
        if isinstance(value, type)
        and issubclass(value, enum.Enum)
        and value.__module__ == app_enums.__name__
    ]
    return JsonPlusSerializer(allowed_msgpack_modules=ours)


class WorkflowBusyError(RuntimeError):
    pass


class WorkflowRunner:
    def __init__(self) -> None:
        self._pool: AsyncConnectionPool | None = None
        self._graphs: dict[str, Any] = {}
        self._locks: dict[uuid.UUID, asyncio.Lock] = {}
        self._setup_lock = asyncio.Lock()

    async def _graph(self, workflow: str) -> Any:
        async with self._setup_lock:
            if self._pool is None:
                conninfo = get_settings().database_url.replace("+psycopg", "")
                pool = AsyncConnectionPool(
                    conninfo,
                    open=False,
                    max_size=5,
                    kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                )
                await pool.open()
                saver = AsyncPostgresSaver(pool, serde=checkpoint_serializer())  # type: ignore[arg-type]
                await saver.setup()
                self._pool = pool
                self._graphs = {
                    name: build().compile(checkpointer=saver) for name, build in BUILDERS.items()
                }
        return self._graphs[workflow]

    async def setup(self) -> None:
        """Create the checkpoint tables (idempotent); call once at startup."""
        await self._graph(WorkflowName.CREDENTIAL_MONITOR)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
        self._pool = None
        self._graphs = {}

    async def create_run(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        workflow: WorkflowName,
        *,
        trigger: str,
        actor: Actor,
    ) -> WorkflowRun:
        busy = await session.scalar(
            select(WorkflowRun.id).where(
                WorkflowRun.tenant_id == tenant_id,
                WorkflowRun.workflow == workflow,
                WorkflowRun.status.in_([s.value for s in ACTIVE]),
            )
        )
        if busy:
            raise WorkflowBusyError(f"{workflow} is already running")
        run = WorkflowRun(
            tenant_id=tenant_id,
            workflow=workflow,
            trigger=trigger,
            started_by=actor.label,
            status=RunStatus.RUNNING,
            started_at=datetime.now(UTC),
        )
        session.add(run)
        await session.flush()
        for seq, node in enumerate(WORKFLOWS[workflow].nodes):
            session.add(WorkflowStep(run_id=run.id, seq=seq, node=node.id))
        await audit.record(
            session,
            tenant_id=tenant_id,
            actor=actor,
            action="workflow.started",
            entity_type="workflow_run",
            entity_id=run.id,
            data={"workflow": workflow, "trigger": trigger},
        )
        await session.commit()
        return run

    async def execute(self, run_id: uuid.UUID, payload: Any = "start") -> None:
        """Run (or continue) a workflow until it completes, fails or pauses."""
        lock = self._locks.setdefault(run_id, asyncio.Lock())
        async with lock:
            async with get_sessionmaker()() as session:
                run = await session.get_one(WorkflowRun, run_id)
                if run.status in (RunStatus.COMPLETED, RunStatus.FAILED):
                    return
                run.status = RunStatus.RUNNING
                workflow, tenant_id = run.workflow, run.tenant_id
                await session.commit()
            config = {"configurable": {"thread_id": str(run_id)}}
            if payload == "start":
                graph_input: Any = {"tenant_id": str(tenant_id), "run_id": str(run_id)}
            elif payload is None:
                graph_input = None  # continue from the last checkpoint
            else:
                graph_input = Command(resume=payload)
            try:
                graph = await self._graph(workflow)
                result = await graph.ainvoke(graph_input, config)
            except Exception as exc:
                log.error("workflow.failed", run_id=str(run_id), error=str(exc))
                await self._finish(run_id, RunStatus.FAILED, error=f"{type(exc).__name__}: {exc}")
                return
            interrupts = result.get("__interrupt__") if isinstance(result, dict) else None
            if interrupts:
                value = interrupts[0].value or {}
                status = (
                    RunStatus.WAITING_FOR_CALLS
                    if "waiting_for_calls" in value
                    else RunStatus.AWAITING_APPROVAL
                )
                async with get_sessionmaker()() as session:
                    run = await session.get_one(WorkflowRun, run_id)
                    run.status = status
                    await session.commit()
                return
            await self._finish(run_id, RunStatus.COMPLETED, summary=result.get("summary", {}))

    async def _finish(
        self,
        run_id: uuid.UUID,
        status: RunStatus,
        *,
        summary: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        async with get_sessionmaker()() as session:
            run = await session.get_one(WorkflowRun, run_id)
            run.status = status
            run.finished_at = datetime.now(UTC)
            run.summary = summary or {}
            run.error = error[:2000] if error else None
            if status == RunStatus.FAILED:
                steps = await session.scalars(
                    select(WorkflowStep).where(
                        WorkflowStep.run_id == run_id,
                        WorkflowStep.status.in_([StepStatus.PENDING, StepStatus.RUNNING]),
                    )
                )
                for step in steps:
                    step.status = (
                        StepStatus.FAILED
                        if step.status == StepStatus.RUNNING
                        else StepStatus.SKIPPED
                    )
            await audit.record(
                session,
                tenant_id=run.tenant_id,
                actor=Actor.system(run.workflow),
                action=f"workflow.{status}",
                entity_type="workflow_run",
                entity_id=run.id,
                data=summary or {"error": error},
            )
            await session.commit()

    async def resume_if_ready(self, run_id: uuid.UUID) -> bool:
        """Continue a paused run once nothing it waits for is outstanding."""
        async with get_sessionmaker()() as session:
            run = await session.get(WorkflowRun, run_id)
            if run is None or run.status != RunStatus.AWAITING_APPROVAL:
                return False
            if await open_tasks_for_run(session, run_id):
                return False
        await self.execute(run_id, {"decided": True})
        return True

    async def resume_after_calls(self, run_id: uuid.UUID) -> bool:
        from app.core.enums import CallStatus
        from app.models.call import Call

        async with get_sessionmaker()() as session:
            run = await session.get(WorkflowRun, run_id)
            if run is None or run.status != RunStatus.WAITING_FOR_CALLS:
                return False
            live = await session.scalar(
                select(Call.id).where(
                    Call.workflow_run_id == run_id,
                    Call.status.in_([CallStatus.QUEUED, CallStatus.IN_PROGRESS]),
                )
            )
            if live:
                return False
        await self.execute(run_id, {"calls_finished": True})
        return True

    async def recover(self) -> int:
        """After a restart, continue runs that were mid-flight from their checkpoint."""
        async with get_sessionmaker()() as session:
            ids = list(
                await session.scalars(
                    select(WorkflowRun.id).where(WorkflowRun.status == RunStatus.RUNNING)
                )
            )
        for run_id in ids:
            await self.execute(run_id, None)
        return len(ids)


runner = WorkflowRunner()
