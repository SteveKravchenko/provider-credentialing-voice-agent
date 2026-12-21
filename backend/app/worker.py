"""Scheduled jobs: daily credential monitoring, follow-up call sweeps, data refresh.

The scheduler runs inside every API process. Each job first takes a Postgres
advisory lock, so when several replicas fire the same job only one does the work.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import delete, select, text, update

from app.agents.runner import WorkflowBusyError, runner
from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.enums import WorkflowName
from app.core.logging import log
from app.models.call import Call, CallEvent
from app.models.tenant import Tenant
from app.models.verification import DatasetImport
from app.services.audit import Actor
from app.services.enrollments import due_for_follow_up
from app.services.verification import oig

_scheduler: AsyncIOScheduler | None = None
_background: set[asyncio.Task[None]] = set()


def _lock_key(name: str) -> int:
    return int.from_bytes(
        hashlib.sha256(f"credvoice-job:{name}".encode()).digest()[:8], signed=True
    )


async def exclusive[T](name: str, job: Callable[..., Awaitable[T]], *args: object) -> T | None:
    """Run ``job`` only if no other process is running the job called ``name``."""
    engine = get_engine()
    # Autocommit: holding the lock must not hold a transaction open.
    async with engine.connect() as raw:
        conn = await raw.execution_options(isolation_level="AUTOCOMMIT")
        key = _lock_key(name)
        if not await conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}):
            log.info("scheduler.job_skipped", job=name, reason="running elsewhere")
            return None
        try:
            return await job(*args)
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})


async def _tenant_ids() -> list[uuid.UUID]:
    async with get_sessionmaker()() as session:
        return list(await session.scalars(select(Tenant.id)))


async def start_for_tenant(tenant_id: uuid.UUID, workflow: WorkflowName) -> uuid.UUID | None:
    async with get_sessionmaker()() as session:
        if workflow == WorkflowName.ENROLLMENT_FOLLOWUP and not await due_for_follow_up(
            session, tenant_id, limit=1
        ):
            return None
        try:
            run = await runner.create_run(
                session, tenant_id, workflow, trigger="schedule", actor=Actor.system("scheduler")
            )
        except WorkflowBusyError:
            return None
    await runner.execute(run.id)
    return run.id


async def run_for_all_tenants(workflow: WorkflowName) -> int:
    started = 0
    for tenant_id in await _tenant_ids():
        try:
            if await start_for_tenant(tenant_id, workflow):
                started += 1
        except Exception as exc:  # one tenant must not stop the others
            log.error("scheduler.run_failed", tenant_id=str(tenant_id), error=str(exc))
    log.info("scheduler.runs_started", workflow=workflow, count=started)
    return started


async def refresh_leie() -> None:
    settings = get_settings()
    if settings.verification_mode != "live":
        return
    async with get_sessionmaker()() as session:
        count = await oig.import_from_url(session, settings.oig_leie_csv_url)
        await session.commit()
    log.info("scheduler.leie_refreshed", rows=count)


async def ensure_leie_loaded() -> None:
    """A new live installation loads the exclusion list now, not next Monday."""
    if get_settings().verification_mode != "live":
        return
    async with get_sessionmaker()() as session:
        if await session.scalar(select(DatasetImport.id).limit(1)) is not None:
            return
    await exclusive("leie_refresh", refresh_leie)


async def purge_transcripts() -> int:
    """Delete call transcripts older than each tenant's retention period."""
    purged = 0
    async with get_sessionmaker()() as session:
        for tenant in await session.scalars(select(Tenant)):
            cutoff = datetime.now(UTC) - timedelta(
                days=int(tenant.setting("transcript_retention_days"))
            )
            old = select(Call.id).where(Call.tenant_id == tenant.id, Call.created_at < cutoff)
            result = await session.execute(delete(CallEvent).where(CallEvent.call_id.in_(old)))
            await session.execute(
                update(Call)
                .where(Call.tenant_id == tenant.id, Call.created_at < cutoff)
                .values(recording_url=None)
            )
            purged += result.rowcount or 0  # type: ignore[attr-defined]
        await session.commit()
    return purged


async def start_scheduler() -> None:
    global _scheduler
    settings = get_settings()
    task = asyncio.create_task(_recover())
    _background.add(task)
    task.add_done_callback(_background.discard)
    if not settings.scheduler_enabled:
        return
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        exclusive,
        "cron",
        hour=settings.monitor_cron_hour,
        minute=0,
        args=["credential_monitor", run_for_all_tenants, WorkflowName.CREDENTIAL_MONITOR],
        id="credential_monitor",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        exclusive,
        "interval",
        minutes=settings.followup_interval_minutes,
        args=["enrollment_followup", run_for_all_tenants, WorkflowName.ENROLLMENT_FOLLOWUP],
        id="enrollment_followup",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        exclusive,
        "cron",
        day_of_week="mon",
        hour=5,
        args=["leie_refresh", refresh_leie],
        id="leie_refresh",
    )
    scheduler.add_job(
        exclusive,
        "cron",
        hour=3,
        minute=30,
        args=["transcript_retention", purge_transcripts],
        id="transcript_retention",
    )
    scheduler.start()
    _scheduler = scheduler
    log.info("scheduler.started", jobs=[j.id for j in scheduler.get_jobs()])


async def _recover() -> None:
    try:
        await runner.setup()
        count = await runner.recover()
        if count:
            log.info("workflow.recovered", runs=count)
    except Exception as exc:
        log.error("workflow.recover_failed", error=str(exc))
    try:
        await ensure_leie_loaded()
    except Exception as exc:  # the weekly job retries
        log.error("scheduler.leie_initial_load_failed", error=str(exc))


async def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
