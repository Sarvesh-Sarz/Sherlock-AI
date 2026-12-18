"""A re-check: measuring again to see whether a finding is still there.

Sherlock investigates, recommends, and (here) verifies. A re-check re-runs
the same tools the case used and compares the findings from the first
check with the findings now.

What it can and cannot say. "No longer detected" means the measurement that
raised the finding no longer does. It does not prove every symptom is gone,
and it never says "fixed". A tool that could not be measured again is
reported as unknown, never as cleared: a missing reading is not a healthy one.
"""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

from app.models.tool_result import ToolResult


class RecheckStatus(str, Enum):
    CLEARED = "cleared"              # measured again; no longer detected
    STILL_PRESENT = "still_present"  # measured again; detected again
    UNKNOWN = "unknown"              # could not be measured again
    NEW = "new"                      # not in the first check; detected now


class RecheckOutcome(str, Enum):
    CLEARED = "cleared"
    PARTLY_CLEARED = "partly_cleared"
    STILL_PRESENT = "still_present"
    NEW_FINDINGS = "new_findings"
    NOTHING_FLAGGED = "nothing_flagged"
    COULD_NOT_VERIFY = "could_not_verify"


class RecheckItem(BaseModel):
    """One finding, compared between the first check and now."""

    title: str
    status: RecheckStatus
    before: str | None = Field(None, description="The reading that raised it in the first check.")
    after: str | None = Field(None, description="The reading now, when it is detected again.")


class Recheck(BaseModel):
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    outcome: RecheckOutcome
    summary: str
    items: list[RecheckItem] = Field(default_factory=list)
    evidence: list[ToolResult] = Field(
        default_factory=list, description="Everything measured in this re-check, failures included."
    )
