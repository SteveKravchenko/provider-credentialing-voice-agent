"""Workflow catalogue: node titles and layout used by the API and the canvas."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.enums import WorkflowName


@dataclass(frozen=True, slots=True)
class NodeDef:
    id: str
    title: str
    description: str
    kind: str  # task | agent | gate | voice


@dataclass(frozen=True, slots=True)
class WorkflowDef:
    name: WorkflowName
    title: str
    description: str
    trigger: str
    nodes: tuple[NodeDef, ...]


WORKFLOWS: dict[str, WorkflowDef] = {
    WorkflowName.CREDENTIAL_MONITOR: WorkflowDef(
        WorkflowName.CREDENTIAL_MONITOR,
        "Credential monitoring",
        "Re-verifies every active provider and ranks expiring or failed credentials.",
        "Daily schedule or manual",
        (
            NodeDef(
                "load", "Load providers", "Collects active providers and their credentials", "task"
            ),
            NodeDef(
                "verify_sources",
                "Verify sources",
                "NPPES, OIG exclusion list and state boards",
                "agent",
            ),
            NodeDef(
                "evaluate",
                "Evaluate findings",
                "Ranks expiries and verification issues by severity",
                "agent",
            ),
            NodeDef(
                "approval_gate", "Approval gate", "Critical findings wait for a reviewer", "gate"
            ),
            NodeDef(
                "apply",
                "Apply decisions",
                "Flags approved providers and records dismissals",
                "task",
            ),
        ),
    ),
    WorkflowName.ENROLLMENT_FOLLOWUP: WorkflowDef(
        WorkflowName.ENROLLMENT_FOLLOWUP,
        "Enrollment follow-up",
        "Calls payers about applications that are due for a status check.",
        "Hourly schedule or manual",
        (
            NodeDef(
                "select_due",
                "Select due applications",
                "Open applications past their follow-up date",
                "task",
            ),
            NodeDef(
                "place_calls",
                "Call payers",
                "Voice agent phones each payer's provider line",
                "voice",
            ),
            NodeDef(
                "triage", "Triage results", "Applies confident results, queues the rest", "agent"
            ),
            NodeDef(
                "review_gate",
                "Review gate",
                "Adverse or uncertain results wait for a reviewer",
                "gate",
            ),
            NodeDef(
                "update_records",
                "Update records",
                "Summarises changes and schedules the next check",
                "task",
            ),
        ),
    ),
}
