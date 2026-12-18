"""Domain model for an investigation ("case").

This is the internal representation the service and repository layer
work with. It's kept separate from the API schemas in
`app.schemas.investigation` on purpose: the wire format (what the
frontend sees) and the internal shape (what Planner/Reasoner/Memory will
eventually read and write) are allowed to evolve independently.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from app.models.troubleshooting_session import TroubleshootingSession

from app.models.investigation_plan import InvestigationPlan
from app.models.investigation_report import InvestigationReport
from app.models.recheck import Recheck
from app.models.tool_result import ToolResult
from app.models.trace import TraceEvent


class CaseStatus(str, Enum):
    """Lifecycle states of an investigation.

    Only RECEIVED and INVESTIGATING are reachable today: every case is
    planned (see `app.planner.planner.Planner`) and, if the plan calls
    for it, has `cpu` run against it. The remaining states describe the
    rest of the pipeline the later components (Tool Manager, Reasoner,
    Report Generator) are expected to drive the case through.
    """

    RECEIVED = "received"
    PLANNING = "planning"
    INVESTIGATING = "investigating"
    REASONING = "reasoning"
    REPORTING = "reporting"
    RESOLVED = "resolved"
    FAILED = "failed"


@dataclass(frozen=True)
class CaseSummary:
    """The few fields needed to list a case without loading all of it."""

    case_id: str
    problem_description: str
    status: CaseStatus
    created_at: datetime
    updated_at: datetime


@dataclass
class Investigation:
    """A single investigation, from intake through to a resolved report."""

    case_id: str
    problem_description: str
    status: CaseStatus
    created_at: datetime
    updated_at: datetime
    plan: InvestigationPlan | None = None
    evidence: list[ToolResult] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    report: InvestigationReport | None = None
    troubleshooting_session: TroubleshootingSession | None = None
    trace: list[TraceEvent] = field(default_factory=list)
    rechecks: list[Recheck] = field(default_factory=list)

    @classmethod
    def new(cls, problem_description: str) -> "Investigation":
        """Create a freshly-received investigation with a generated case ID."""
        now = datetime.now(timezone.utc)
        return cls(
            case_id=str(uuid4()),
            problem_description=problem_description,
            status=CaseStatus.RECEIVED,
            created_at=now,
            updated_at=now,
        )

    def summary(self) -> CaseSummary:
        return CaseSummary(
            case_id=self.case_id,
            problem_description=self.problem_description,
            status=self.status,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )

    def set_plan(self, plan: InvestigationPlan) -> None:
        """Attach the planner's output and refresh the update time."""
        self.plan = plan
        self.updated_at = datetime.now(timezone.utc)

    def add_evidence(self, result: ToolResult) -> None:
        """Attach a diagnostic tool's result and refresh the update time.

        Kept on the entity itself, rather than left to callers to mutate
        `evidence` and `updated_at` separately, so "evidence changed" and
        "the record was updated" can never drift apart.
        """
        self.evidence.append(result)
        self.updated_at = datetime.now(timezone.utc)

    def mark_status(self, status: CaseStatus) -> None:
        """Transition to a new lifecycle status and refresh the update time."""
        self.status = status
        self.updated_at = datetime.now(timezone.utc)

    def set_report(self, report: InvestigationReport) -> None:
        self.report = report

    def add_recheck(self, recheck: Recheck) -> None:
        """Record another measurement of the same machine. The first check is never altered."""
        self.rechecks.append(recheck)
        self.updated_at = datetime.now(timezone.utc)

    def set_trace(self, trace: list[TraceEvent]) -> None:
        """Attach the investigation timeline recorded by the graph."""
        self.trace = list(trace)
        self.updated_at = datetime.now(timezone.utc)

    def set_troubleshooting_session(
        self,
        session: TroubleshootingSession,
    ) -> None:
        """Attach or replace the investigation's troubleshooting session."""

        self.troubleshooting_session = session
        self.updated_at = datetime.now(timezone.utc)