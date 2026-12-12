"""BaselineReasoner — the deterministic, rule-based `Reasoner`.

Not an LLM, and doesn't pretend to be one. Every hypothesis it produces
comes from `app.reasoning.signals.detect_signals`'s fixed threshold
rules over real evidence values — nothing here is generated,
paraphrased, or inferred beyond formatting a number into a sentence.
That's what makes every claim traceable by construction: a supporting-
evidence string is built directly from a real field on a real
`ToolResult`, so there's no step where something could be invented.

This is deliberately the "smallest useful" reasoning implementation
(see the project's model-strategy requirement) — it exists to give
`Reasoner`'s contract a real, working, fully-tested implementation
today, and to make swapping in a local-LLM-backed `Reasoner` later a
matter of implementing the same interface, not restructuring anything
that calls it.
"""

import re
from dataclasses import dataclass
from collections.abc import Iterable
from datetime import datetime, timezone

from app.models.investigation_plan import InvestigationPlan
from app.models.investigation_report import (
    Confidence,
    Hypothesis,
    InvestigationReport,
    Recommendation,
)
from app.models.research_result import ResearchResult
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.reasoner import NO_RESEARCH_NOTICE, Reasoner
from app.reasoning.grounding import overall_confidence
from app.reasoning.signals import Signal, detect_signals

REASONING_METHOD = "deterministic_baseline"


class BaselineReasoner(Reasoner):
    """Deterministic, rule-based `Reasoner`.

    Never raises in practice: its own logic is pure and operates only
    on already-validated evidence, so there's no external failure mode
    to guard against the way a future LLM-backed reasoner would need to
    (see `Reasoner.investigate`'s docstring on why the interface still
    permits raising).
    """

    def investigate(
        self,
        case_id: str,
        problem_description: str,
        plan: InvestigationPlan,
        evidence: list[ToolResult],
        research: list[ResearchResult],
    ) -> InvestigationReport:
        signals = detect_signals(evidence)
        hypotheses = [_hypothesis_from_signal(signal) for signal in signals]

        return InvestigationReport(
            case_id=case_id,
            problem_description=problem_description,
            summary=build_summary(problem_description, hypotheses, evidence),
            hypotheses=hypotheses,
            evidence_used=evidence,
            # With no findings there is nothing to fix, but the person still has a
            # problem, so give them the steps that narrow it down.
            recommendations=_recommendations_from_signals(signals)
            or _next_steps_when_nothing_is_wrong(problem_description, evidence),
            confidence=overall_confidence(hypotheses),
            research_sources=research,
            research_notice=None if research else NO_RESEARCH_NOTICE,
            reasoning_method=REASONING_METHOD,
            created_at=datetime.now(timezone.utc),
        )


def _hypothesis_from_signal(signal: Signal) -> Hypothesis:
    return Hypothesis(
        title=signal.title,
        explanation=signal.explanation,
        supporting_evidence=signal.supporting_evidence,
        contradicting_evidence=[],
        confidence=signal.confidence,
    )


def build_summary(
    problem_description: str,
    hypotheses: list[Hypothesis],
    evidence: list[ToolResult] | None = None,
    analysis: str = "rules",
) -> str:
    """The report summary, built from verified facts only.

    `analysis` says what produced the hypotheses: "rules" (the rule-based
    checks alone) or "rules_and_ai" (rule-based checks plus an AI model whose
    suggestions were checked against the evidence). It only changes the
    wording of what was done; never what was found.
    """
    note = _connection_note(problem_description, evidence or [])
    ai_assisted = analysis == "rules_and_ai"

    if not hypotheses:
        basis = (
            "either its rule-based checks or an AI model whose suggestions were checked against the "
            "collected evidence"
            if ai_assisted
            else "its current baseline (non-AI) rule set"
        )
        return (
            f'Sherlock reviewed the evidence collected for "{problem_description}" and did not '
            f"find a signal strong enough to flag as a likely contributing factor, based on {basis}. "
            "This does not rule out a cause outside what the current diagnostic tools check." + note
        )

    factor_word = "factor" if len(hypotheses) == 1 else "factors"
    method = (
        "Findings come from Sherlock's rule-based checks plus an AI model whose suggestions were "
        "checked against the collected evidence."
        if ai_assisted
        else "This is a baseline, rule-based analysis — no AI reasoning model is currently configured."
    )
    return (
        f'Sherlock reviewed the evidence collected for "{problem_description}" and identified '
        f"{len(hypotheses)} possible contributing {factor_word}, listed below with their "
        f"supporting evidence. {method}" + note
    )


_INTERNET_COMPLAINT = re.compile(r"\b(wi-?fi|wireless|internet|network|online|browsing)\b", re.IGNORECASE)
_SPEED_COMPLAINT = re.compile(r"\b(slow|speed|mbps|lag|laggy|buffering|latency)\b", re.IGNORECASE)

_WIFI_HEALTHY_SIGNAL_PERCENT = 40
_WIFI_HEALTHY_LINK_MBPS = 50
_NETWORK_HEALTHY_RESPONSE_MS = 500
_NETWORK_HEALTHY_DNS_MS = 300


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _healthy_wifi(evidence: list[ToolResult]) -> tuple[float, float] | None:
    """(signal %, link Mbps) if there is a real, successful, healthy Wi-Fi reading."""
    for item in evidence:
        if item.tool_name != "wifi" or item.status != ToolStatus.SUCCESS:
            continue
        payload = item.payload
        signal, speed = _number(payload.get("signal_percent")), _number(payload.get("link_speed_mbps"))
        if (
            payload.get("connected") is True
            and signal is not None and signal >= _WIFI_HEALTHY_SIGNAL_PERCENT
            and speed is not None and speed >= _WIFI_HEALTHY_LINK_MBPS
        ):
            return signal, speed
    return None


def _healthy_network_response_ms(evidence: list[ToolResult]) -> float | None:
    """First-response time if the internet check succeeded and looked healthy."""
    for item in evidence:
        if item.tool_name != "network" or item.status != ToolStatus.SUCCESS:
            continue
        payload = item.payload
        response, dns = _number(payload.get("first_byte_ms")), _number(payload.get("dns_ms"))
        failed = _number(payload.get("failed_samples")) or 0
        if (
            payload.get("response_ok") is True
            and failed == 0
            and response is not None and response < _NETWORK_HEALTHY_RESPONSE_MS
            and dns is not None and dns < _NETWORK_HEALTHY_DNS_MS
        ):
            return response
    return None


@dataclass(frozen=True)
class _HealthyConnection:
    """A connection complaint where the measurements themselves look fine.

    `kind` is "speed" (the complaint is about slowness) or "not_reproduced"
    (anything else: "not working", "keeps dropping"). The numbers are the real
    readings, so the note and the next steps cite exactly the same facts.
    """

    kind: str
    signal: float
    link_mbps: float
    response_ms: float | None


def _healthy_connection(problem_description: str, evidence: list[ToolResult]) -> _HealthyConnection | None:
    """Only for connection complaints, and only when the readings were real,
    successful and healthy, so it never reassures on the basis of a failed or
    missing measurement."""
    if not _INTERNET_COMPLAINT.search(problem_description):
        return None

    wifi = _healthy_wifi(evidence)
    if wifi is None:
        return None
    signal, speed = wifi

    if _SPEED_COMPLAINT.search(problem_description):
        return _HealthyConnection("speed", signal, speed, _healthy_network_response_ms(evidence))

    response = _healthy_network_response_ms(evidence)
    if response is None:
        return None
    return _HealthyConnection("not_reproduced", signal, speed, response)


def _connection_note(problem_description: str, evidence: list[ToolResult]) -> str:
    """Say what healthy connection evidence does and does not show.

    - Speed complaint: link rate is the speed between this PC and the
      router, not the internet speed, so the slowdown may be beyond the link.
    - Anything else ("not working", "keeps dropping"): Sherlock could not
      reproduce the problem. A snapshot cannot catch an intermittent fault,
      and the report says so rather than inventing a cause.
    """
    healthy = _healthy_connection(problem_description, evidence)
    if healthy is None:
        return ""

    if healthy.kind == "speed":
        return (
            f" The Wi-Fi link itself looked healthy ({healthy.signal:.0f}% signal, {healthy.link_mbps:g} Mbps "
            "link rate). Link rate is the speed between this PC and the router, not the speed of "
            "your internet connection, so a slowdown may come from beyond the Wi-Fi link, such "
            "as the network's internet service or its limits."
        )

    return (
        f" Sherlock could not reproduce a connection problem: Wi-Fi was connected ({healthy.signal:.0f}% "
        f"signal) and the internet check succeeded (first response in {healthy.response_ms:.0f} ms). If the "
        "problem comes and goes, run Sherlock again while it is happening."
    )


def _next_steps_when_nothing_is_wrong(problem_description: str, evidence: list[ToolResult]) -> list[Recommendation]:
    """What to do when the measurements are healthy but the user still has a problem.

    A report with no findings and no recommendations leaves the person with
    nothing to try. These are not fixes (nothing is known to be broken); they
    are the steps that separate "this PC" from "the network" and catch a fault
    that a check made at a good moment cannot show.
    """
    healthy = _healthy_connection(problem_description, evidence)
    if healthy is None:
        return []

    if healthy.kind == "speed":
        return [
            Recommendation(
                title="Find out whether the slowness is on your network or beyond it",
                reason=(
                    f"Based on: Wi-Fi signal {healthy.signal:.0f}% and link rate {healthy.link_mbps:g} Mbps, "
                    "both healthy."
                ),
                steps=[
                    "Run a speed test, such as fast.com, on this PC and note the result.",
                    "Run the same test on another device on the same network.",
                    "If both are slow, the limit is the network or internet service. On your own network, "
                    "restart the router and test again. On a work or school network, ask IT whether speeds "
                    "are limited per user.",
                    "If only this PC is slow, restart it and run Sherlock again.",
                ],
                expected_result="You can tell whether the limit is this PC or the network.",
                priority="medium",
            )
        ]

    return [
        Recommendation(
            title="Catch the problem while it is happening",
            reason=(
                f"Based on: Wi-Fi connected at {healthy.signal:.0f}% signal and the internet check "
                f"succeeded (first response in {healthy.response_ms:.0f} ms)."
            ),
            steps=[
                "Run Sherlock again the moment the problem happens. A check made while everything works "
                "cannot show a fault that comes and goes.",
                "Note exactly what fails: every website, one app, or one device.",
                "Try the same thing on another device on the same network.",
                "If only this PC is affected, run Sherlock on it while it is failing and compare the new report.",
            ],
            expected_result="A report taken during the fault, which can show what a check made while everything works cannot.",
            priority="medium",
        )
    ]


_PRIORITY_BY_CONFIDENCE = {Confidence.HIGH: "high", Confidence.MEDIUM: "medium", Confidence.LOW: "low"}
_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _recommendations_from_signals(signals: list[Signal]) -> list[Recommendation]:
    """One recommendation per distinct action, most important first.

    Each carries a short action title, concrete numbered steps, and an
    expected result written for that action (a diagnostic step such as
    "try another device" must not promise that a problem will be fixed).
    The reason cites the measurement behind it rather than repeating the
    hypothesis explanation, which is already shown above it in the report.
    """
    recommendations: list[Recommendation] = []
    seen: set[str] = set()

    for signal in signals:
        title = signal.action or signal.recommendation
        if title in seen:
            continue
        seen.add(title)

        recommendations.append(
            Recommendation(
                title=title,
                reason=_reason_for(signal),
                steps=list(signal.steps) or [signal.recommendation],
                expected_result=signal.expected_result or "Re-run Sherlock afterwards to see whether the finding has changed.",
                priority=_PRIORITY_BY_CONFIDENCE[signal.confidence],
            )
        )

    # Stable: equally important recommendations keep the order Sherlock found them in.
    recommendations.sort(key=lambda rec: _PRIORITY_ORDER[rec.priority])
    return recommendations


def _reason_for(signal: Signal) -> str:
    if signal.supporting_evidence:
        return f"Based on: {signal.supporting_evidence[0]}"
    return signal.title
