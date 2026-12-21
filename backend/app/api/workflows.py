"""Agent workflows, their runs, the review queue and the dashboard."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.agents.definitions import WORKFLOWS
from app.agents.runner import ACTIVE, WorkflowBusyError, runner
from app.api.deps import EditorDep, PrincipalDep, SessionDep
from app.core.enums import (
    OPEN_ENROLLMENT_STATUSES,
    ProviderStatus,
    ReviewStatus,
    RunStatus,
    StepStatus,
    WorkflowName,
)
from app.models.call import Call
from app.models.enrollment import Enrollment
from app.models.provider import Credential, Provider
from app.models.workflow import ReviewTask, WorkflowRun
from app.schemas.common import Page
from app.schemas.workflows import (
    DashboardOut,
    DecisionIn,
    NodeOut,
    ReviewTaskOut,
    RunDetail,
    RunOut,
    StepOut,
    WorkflowOut,
)
from app.services.audit import Actor
from app.services.reviews import decide

router = APIRouter(prefix="/api", tags=["workflows"])


def run_out(run: WorkflowRun) -> RunOut:
    end = run.finished_at
    return RunOut(
        id=run.id,
        workflow=run.workflow,
        title=WORKFLOWS[run.workflow].title,
        status=run.status,
        trigger=run.trigger,
        started_by=run.started_by,
        started_at=run.started_at,
        finished_at=end,
        duration_ms=int((end - run.started_at).total_seconds() * 1000) if end else None,
        steps_done=sum(1 for s in run.steps if s.status in (StepStatus.DONE, StepStatus.SKIPPED)),
        steps_total=len(run.steps),
        summary=run.summary or {},
        error=run.error,
    )


def _runs_query(tenant_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return (
        select(WorkflowRun)
        .where(WorkflowRun.tenant_id == tenant_id)
        .options(selectinload(WorkflowRun.steps))
    )


@router.get("/workflows", response_model=list[WorkflowOut])
async def list_workflows(principal: PrincipalDep, session: SessionDep) -> list[WorkflowOut]:
    out = []
    for name, wf in WORKFLOWS.items():
        base = (WorkflowRun.tenant_id == principal.tenant_id, WorkflowRun.workflow == name)
        total = await session.scalar(select(func.count()).where(*base)) or 0
        finished = (
            await session.scalar(
                select(func.count()).where(
                    *base, WorkflowRun.status.in_([RunStatus.COMPLETED, RunStatus.FAILED])
                )
            )
            or 0
        )
        completed = (
            await session.scalar(
                select(func.count()).where(*base, WorkflowRun.status == RunStatus.COMPLETED)
            )
            or 0
        )
        last = await session.scalar(
            select(WorkflowRun).where(*base).order_by(WorkflowRun.started_at.desc()).limit(1)
        )
        active = await session.scalar(
            select(WorkflowRun.id)
            .where(
                *base,
                WorkflowRun.status.in_([*(s.value for s in ACTIVE), RunStatus.AWAITING_APPROVAL]),
            )
            .limit(1)
        )
        out.append(
            WorkflowOut(
                name=name,
                title=wf.title,
                description=wf.description,
                trigger=wf.trigger,
                nodes=[
                    NodeOut(id=n.id, title=n.title, description=n.description, kind=n.kind)
                    for n in wf.nodes
                ],
                runs=total,
                success_rate=round(completed / finished, 3) if finished else None,
                last_run_at=last.started_at if last else None,
                last_status=last.status if last else None,
                active_run_id=active,
            )
        )
    return out


@router.post("/workflows/{name}/runs", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
async def start_run(
    name: WorkflowName, principal: EditorDep, session: SessionDep, tasks: BackgroundTasks
) -> RunOut:
    try:
        run = await runner.create_run(
            session, principal.tenant_id, name, trigger="manual", actor=Actor.of(principal)
        )
    except WorkflowBusyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    run = await session.scalar(_runs_query(principal.tenant_id).where(WorkflowRun.id == run.id))
    assert run is not None
    out = run_out(run)
    await session.commit()  # no open transaction while the run executes
    tasks.add_task(runner.execute, out.id)
    return out


@router.get("/workflow-runs", response_model=Page[RunOut])
async def list_runs(
    principal: PrincipalDep,
    session: SessionDep,
    workflow: WorkflowName | None = None,
    run_status: RunStatus | None = Query(None, alias="status"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[RunOut]:
    query = _runs_query(principal.tenant_id)
    if workflow:
        query = query.where(WorkflowRun.workflow == workflow)
    if run_status:
        query = query.where(WorkflowRun.status == run_status)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(
        query.order_by(WorkflowRun.started_at.desc()).limit(limit).offset(offset)
    )
    return Page(items=[run_out(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/workflow-runs/{run_id}", response_model=RunDetail)
async def read_run(run_id: uuid.UUID, principal: PrincipalDep, session: SessionDep) -> RunDetail:
    run = await session.scalar(_runs_query(principal.tenant_id).where(WorkflowRun.id == run_id))
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    tasks = await session.scalars(
        select(ReviewTask).where(ReviewTask.run_id == run_id).order_by(ReviewTask.created_at)
    )
    return RunDetail(
        **run_out(run).model_dump(),
        steps=[StepOut.model_validate(s) for s in run.steps],
        review_tasks=[ReviewTaskOut.model_validate(t) for t in tasks],
    )


@router.get("/reviews", response_model=Page[ReviewTaskOut])
async def list_reviews(
    principal: PrincipalDep,
    session: SessionDep,
    review_status: ReviewStatus | None = Query(ReviewStatus.OPEN, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[ReviewTaskOut]:
    query = select(ReviewTask).where(ReviewTask.tenant_id == principal.tenant_id)
    if review_status:
        query = query.where(ReviewTask.status == review_status)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(
        query.order_by(ReviewTask.created_at.desc()).limit(limit).offset(offset)
    )
    return Page(
        items=[ReviewTaskOut.model_validate(t) for t in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/reviews/{task_id}/decision", response_model=ReviewTaskOut)
async def decide_review(
    task_id: uuid.UUID,
    body: DecisionIn,
    principal: EditorDep,
    session: SessionDep,
    tasks: BackgroundTasks,
) -> ReviewTaskOut:
    task = await session.scalar(
        select(ReviewTask)
        .where(ReviewTask.id == task_id, ReviewTask.tenant_id == principal.tenant_id)
        .with_for_update()
    )
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review task not found")
    if task.status != ReviewStatus.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, "This task was already decided")
    reason = (body.reason or "").strip() or None
    if body.decision == "reject" and not reason:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give a reason to reject")
    await decide(
        session,
        task,
        approve=body.decision == "approve",
        reason=reason,
        actor=Actor.of(principal),
        status_override=body.status_override,
    )
    out = ReviewTaskOut.model_validate(task)
    await session.commit()
    if out.run_id:
        tasks.add_task(runner.resume_if_ready, out.run_id)
    return out


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(principal: PrincipalDep, session: SessionDep) -> DashboardOut:
    tid = principal.tenant_id
    today = date.today()
    week_ago = datetime.now(UTC) - timedelta(days=7)

    async def count(*where: object, model: type = Provider) -> int:
        return await session.scalar(select(func.count()).select_from(model).where(*where)) or 0  # type: ignore[arg-type]

    calls_7d = await session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Call.hold_seconds), 0),
            func.count().filter(Call.applied == "auto"),
        ).where(Call.tenant_id == tid, Call.created_at >= week_ago)
    )
    n_calls, hold, auto = calls_7d.one()
    open_statuses = [s.value for s in OPEN_ENROLLMENT_STATUSES]
    recent = await session.scalars(
        _runs_query(tid).order_by(WorkflowRun.started_at.desc()).limit(5)
    )
    return DashboardOut(
        providers=await count(
            Provider.tenant_id == tid, Provider.status != ProviderStatus.INACTIVE
        ),
        providers_flagged=await count(
            Provider.tenant_id == tid, Provider.status == ProviderStatus.FLAGGED
        ),
        credentials_expiring_30=await count(
            Credential.tenant_id == tid,
            Credential.expires_on >= today,
            Credential.expires_on <= today + timedelta(days=30),
            model=Credential,
        ),
        credentials_expired=await count(
            Credential.tenant_id == tid, Credential.expires_on < today, model=Credential
        ),
        enrollments_open=await count(
            Enrollment.tenant_id == tid, Enrollment.status.in_(open_statuses), model=Enrollment
        ),
        enrollments_due=await count(
            Enrollment.tenant_id == tid,
            Enrollment.status.in_(open_statuses),
            Enrollment.next_follow_up_on <= today,
            model=Enrollment,
        ),
        open_reviews=await count(
            ReviewTask.tenant_id == tid, ReviewTask.status == ReviewStatus.OPEN, model=ReviewTask
        ),
        calls_7d=n_calls,
        hold_minutes_7d=round(hold / 60, 1),
        auto_applied_7d=auto,
        runs_active=await count(
            WorkflowRun.tenant_id == tid,
            WorkflowRun.status.in_([*(s.value for s in ACTIVE), RunStatus.AWAITING_APPROVAL]),
            model=WorkflowRun,
        ),
        recent_runs=[run_out(r) for r in recent],
    )
