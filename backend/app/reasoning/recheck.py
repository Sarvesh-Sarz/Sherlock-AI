"""Compare two rounds of evidence: what was found, and what is still found.

Deterministic and built only on `detect_signals`, so "still detected" and
"no longer detected" use exactly the rules that raised the finding in the
first place. A finding can only be called cleared if the tool that raised it
was successfully measured again.
"""

from datetime import datetime, timezone

from app.models.recheck import Recheck, RecheckItem, RecheckOutcome, RecheckStatus
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.signals import detect_signals


def build_recheck(
    before: list[ToolResult], after: list[ToolResult], checked_at: datetime | None = None
) -> Recheck:
    before_signals = detect_signals(before)
    after_signals = detect_signals(after)
    measured_again = {item.tool_name for item in after if item.status == ToolStatus.SUCCESS}

    items: list[RecheckItem] = []
    for signal in before_signals:
        reading = signal.supporting_evidence[0] if signal.supporting_evidence else None
        if signal.tool not in measured_again:
            # Not measured again, so nothing can be said: unknown, never "cleared".
            items.append(RecheckItem(title=signal.title, status=RecheckStatus.UNKNOWN, before=reading))
            continue
        still = next((s for s in after_signals if s.title == signal.title), None)
        if still is None:
            items.append(RecheckItem(title=signal.title, status=RecheckStatus.CLEARED, before=reading))
        else:
            now = still.supporting_evidence[0] if still.supporting_evidence else None
            items.append(RecheckItem(title=signal.title, status=RecheckStatus.STILL_PRESENT, before=reading, after=now))

    known = {signal.title for signal in before_signals}
    for signal in after_signals:
        if signal.title not in known:
            now = signal.supporting_evidence[0] if signal.supporting_evidence else None
            items.append(RecheckItem(title=signal.title, status=RecheckStatus.NEW, after=now))

    outcome = _outcome(items)
    return Recheck(
        checked_at=checked_at or datetime.now(timezone.utc),
        outcome=outcome,
        summary=_summary(outcome, items, before_signals),
        items=items,
        evidence=after,
    )


def _titles(items: list[RecheckItem], status: RecheckStatus) -> list[str]:
    return [item.title for item in items if item.status == status]


def _outcome(items: list[RecheckItem]) -> RecheckOutcome:
    cleared = _titles(items, RecheckStatus.CLEARED)
    still = _titles(items, RecheckStatus.STILL_PRESENT)
    unknown = _titles(items, RecheckStatus.UNKNOWN)
    new = _titles(items, RecheckStatus.NEW)
    before_total = len(cleared) + len(still) + len(unknown)

    if before_total == 0:
        return RecheckOutcome.NEW_FINDINGS if new else RecheckOutcome.NOTHING_FLAGGED
    if len(unknown) == before_total:
        return RecheckOutcome.COULD_NOT_VERIFY
    if len(cleared) == before_total:
        return RecheckOutcome.NEW_FINDINGS if new else RecheckOutcome.CLEARED
    if cleared:
        return RecheckOutcome.PARTLY_CLEARED
    return RecheckOutcome.STILL_PRESENT


def _join(titles: list[str]) -> str:
    return "; ".join(titles)


def _summary(outcome: RecheckOutcome, items: list[RecheckItem], before_signals: list) -> str:
    cleared = _titles(items, RecheckStatus.CLEARED)
    still = _titles(items, RecheckStatus.STILL_PRESENT)
    unknown = _titles(items, RecheckStatus.UNKNOWN)
    new = _titles(items, RecheckStatus.NEW)

    if outcome == RecheckOutcome.NOTHING_FLAGGED:
        return (
            "Sherlock measured again. Nothing was flagged in the first check and nothing is flagged now. "
            "If the problem comes and goes, run the re-check while it is happening."
        )
    if outcome == RecheckOutcome.COULD_NOT_VERIFY:
        tools = sorted({s.tool for s in before_signals if s.title in unknown})
        return (
            f"Sherlock could not measure again what the first check found ({', '.join(tools)}), "
            "so it cannot say whether anything changed."
        )

    parts: list[str] = []
    if outcome == RecheckOutcome.NEW_FINDINGS and not (cleared or still or unknown):
        return f"Sherlock measured again and found something new: {_join(new)}."
    if cleared:
        parts.append(f"No longer detected: {_join(cleared)}.")
    if still:
        parts.append(f"Still detected: {_join(still)}.")
    if unknown:
        parts.append(f"Could not be measured again: {_join(unknown)}.")
    if new:
        parts.append(f"New since the first check: {_join(new)}.")
    if outcome == RecheckOutcome.CLEARED:
        parts.append(
            "This shows the measurement changed. It does not prove every symptom is gone."
        )
    return " ".join(parts)
