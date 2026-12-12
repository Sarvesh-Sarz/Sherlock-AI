"""OllamaReasoner — a local LLM-backed `Reasoner`.

Asks a locally-running Ollama (https://ollama.com) instance for ONE thing:
additional plausible contributing factors that Sherlock's rule-based checks
did not already find. Everything else in a report is deliberately not the
model's job:

- `case_id`, `evidence_used`, `research_sources`, `created_at` are attached
  from this reasoner's own inputs. The model never gets the chance to invent
  a piece of evidence or a citation.
- The summary and overall confidence are derived from the hypotheses that
  survive the evidence check (see `app.reasoning.grounding`), never taken
  from the model's own prose or self-assessment.
- Recommendations are written by the rule-based checks, which can give
  tested, specific Windows steps. The model is not asked to write them: they
  were the longest part of its output, they could not be verified against the
  evidence, and they were usually discarded anyway.

Keeping the request this small is what makes it fast. A small local model on
a CPU generates a handful of tokens per second, so every sentence it is asked
to write costs real seconds.

Ollama runs entirely on the user's machine, so no API key is needed and no
data leaves it. This is one interchangeable implementation of `Reasoner` (see
`reasoner.py`): a different local runtime would look the same from everywhere
else in the project.

Never guesses at malformed output. An unreachable Ollama, a non-2xx response,
or a response that does not parse into the expected shape raises
`OllamaReasoningError`; the caller (see `hybrid_reasoner.py`) decides what to
do, and the rule-based report still stands.
"""

import json
import logging
from datetime import datetime, timezone

import httpx
from pydantic import ValidationError

from app.models.investigation_plan import InvestigationPlan
from app.models.investigation_report import Hypothesis, InvestigationReport
from app.models.research_result import ResearchResult
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.grounding import DroppedHypothesis, collect_facts, ground_hypotheses, overall_confidence
from app.reasoning.reasoner import NO_RESEARCH_NOTICE, Reasoner
from app.reasoning.signals import detect_signals

logger = logging.getLogger(__name__)

# Deterministic output: this is analysis of measurements, not creative writing.
_TEMPERATURE = 0
# Ceiling on what the model may write. Three short hypotheses fit comfortably;
# a model that rambles is cut off instead of running for minutes.
_MAX_OUTPUT_TOKENS = 600
# Explicit, so a long prompt cannot silently push the instructions out of a
# smaller default context window.
_CONTEXT_TOKENS = 4096
# Keep the model loaded between investigations so only the first one pays the
# load time.
_KEEP_ALIVE = "30m"
_MAX_HYPOTHESES = 3
# How long to wait to *connect* to Ollama (not to wait for an answer).
_CONNECT_TIMEOUT_SECONDS = 2.0

_SYSTEM_PROMPT = """You are Sherlock AI's diagnostic assistant. You read Windows diagnostic EVIDENCE \
and suggest PLAUSIBLE contributing factors to the problem the user reported about their own machine.

Sherlock's rule-based checks have already run. Their findings are listed under ALREADY FOUND. \
Do not repeat them. Add a factor only if the evidence supports something they missed.

RULES
1. Use only facts that appear in EVIDENCE. Never invent or assume a fact.
2. Every "supporting_evidence" entry must quote a real number from EVIDENCE, copied exactly as \
it appears there, together with what it measures. An entry without a number from EVIDENCE is \
discarded, and a factor with no such entry is discarded.
3. Hedge: say "may be" or "could be contributing". Never state a cause as fact.
4. Stay inside what the user described. Do not widen it to other devices or scenarios.
5. If the evidence supports nothing beyond ALREADY FOUND, return {"hypotheses": []}. That is the \
correct answer when nothing stands out. Never invent a cause to have something to say.
6. At most 3 factors. One sentence per explanation.

Respond with ONLY this JSON object:
{"hypotheses": [{"title": "short title", "explanation": "one hedged sentence", \
"supporting_evidence": ["<what it measures>: <the number, copied from EVIDENCE>"], "confidence": "low" | "medium" | "high"}]}"""

_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "hypotheses": {
            "type": "array",
            "maxItems": _MAX_HYPOTHESES,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "supporting_evidence": {"type": "array", "items": {"type": "string"}},
                    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["title", "explanation", "supporting_evidence", "confidence"],
            },
        }
    },
    "required": ["hypotheses"],
}

_NO_SUPPORTED_CAUSE_SUMMARY = (
    "The AI model did not propose any cause that the collected evidence supports, so no cause is "
    "reported. This does not rule out a problem the current diagnostic tools do not measure."
)


def _review_notes(dropped: list[DroppedHypothesis]) -> list[str]:
    notes: list[str] = []
    for item in dropped:
        shown = item.title if len(item.title) <= 80 else item.title[:77] + "..."
        notes.append(
            f'Removed an AI-suggested cause the collected evidence did not support: "{shown}" ({item.why}).'
        )
    return notes


class OllamaReasoningError(RuntimeError):
    """Raised when Ollama is unreachable or its response can't be used.

    A distinct type (rather than a bare RuntimeError) so a caller can tell
    "no LLM available" from other failures.
    """


class OllamaReasoner(Reasoner):
    """Calls a local Ollama instance's chat API for additional hypotheses."""

    def __init__(self, base_url: str, model: str, timeout_seconds: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds

    def investigate(
        self,
        case_id: str,
        problem_description: str,
        plan: InvestigationPlan,
        evidence: list[ToolResult],
        research: list[ResearchResult],
    ) -> InvestigationReport:
        # Only successfully collected evidence goes in the prompt: a failed
        # tool's payload is an error message, not a fact to reason over. The
        # full `evidence` list, failures included, is still returned in the
        # report's `evidence_used`, because that is an observed fact too.
        successful_evidence = [result for result in evidence if result.status == ToolStatus.SUCCESS]
        user_prompt = _build_user_prompt(problem_description, successful_evidence)

        content, stats = self._call_ollama(user_prompt)
        hypotheses = _parse_hypotheses(content)
        timing = _describe_timing(stats)
        if timing:
            logger.info("Ollama %s: %s", self._model, timing)

        # The prompt asks the model to cite only real evidence, but a prompt
        # cannot make a small model comply. Enforce it on the output: a cause
        # the model cannot back with a real measurement is removed.
        grounding = ground_hypotheses(hypotheses, collect_facts(successful_evidence))

        if grounding.kept:
            factor_word = "factor" if len(grounding.kept) == 1 else "factors"
            summary = (
                f"The AI model proposed {len(grounding.kept)} possible contributing {factor_word}, "
                "each backed by values in the collected evidence."
            )
        else:
            summary = _NO_SUPPORTED_CAUSE_SUMMARY

        return InvestigationReport(
            case_id=case_id,
            problem_description=problem_description,
            summary=summary,
            hypotheses=grounding.kept,
            evidence_used=evidence,
            recommendations=[],
            confidence=overall_confidence(grounding.kept),
            research_sources=research,
            research_notice=None if research else NO_RESEARCH_NOTICE,
            reasoning_method=f"ollama:{self._model}",
            review_notes=_review_notes(grounding.dropped),
            ai_timing=timing,
            created_at=datetime.now(timezone.utc),
        )

    def _call_ollama(self, user_prompt: str) -> tuple[str, dict]:
        """POST to Ollama's chat API; return the message content and the raw response body."""
        try:
            response = httpx.post(
                f"{self._base_url}/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    "format": _RESPONSE_SCHEMA,
                    "stream": False,
                    "keep_alive": _KEEP_ALIVE,
                    "options": {
                        "temperature": _TEMPERATURE,
                        "num_predict": _MAX_OUTPUT_TOKENS,
                        "num_ctx": _CONTEXT_TOKENS,
                    },
                },
                # Connecting to a local server is instant when it is running, so
                # a short connect timeout makes "Ollama is not running" fail
                # fast. The long timeout is only for the model to think.
                timeout=httpx.Timeout(
                    self._timeout_seconds, connect=min(_CONNECT_TIMEOUT_SECONDS, self._timeout_seconds)
                ),
            )

            response.raise_for_status()
            body = response.json()

        except (httpx.HTTPError, ValueError) as exc:
            raise OllamaReasoningError(self._explain_failure(exc)) from exc

        content = body.get("message", {}).get("content") if isinstance(body, dict) else None

        if not isinstance(content, str) or not content:
            raise OllamaReasoningError("Ollama's response did not include message.content.")

        return content, body

    def _explain_failure(self, exc: Exception) -> str:
        """A message a person can act on, instead of a raw socket error code."""
        if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
            return f"Ollama is not running at {self._base_url}. Start Ollama and try again."
        if isinstance(exc, httpx.TimeoutException):
            return (
                f"Ollama did not answer within {self._timeout_seconds:g} seconds "
                f"(model {self._model}); the model may be too slow for this machine."
            )
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
            return f"Ollama does not have the model '{self._model}'. Install it with: ollama pull {self._model}"
        return f"Could not use Ollama at {self._base_url} (model {self._model}): {exc}"


def _parse_hypotheses(raw_text: str) -> list[Hypothesis]:
    """Parse and validate the model's JSON text into hypotheses.

    Deliberately strict: a response that is not JSON, is not an object, or
    has a malformed hypothesis raises rather than being coerced into
    something plausible-looking. Extra keys (a model that still volunteers a
    summary or recommendations) are ignored, since none of that is used.
    """
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise OllamaReasoningError(f"Ollama did not return valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise OllamaReasoningError("Ollama's JSON response was not an object.")

    hypotheses_raw = parsed.get("hypotheses")
    if not isinstance(hypotheses_raw, list):
        raise OllamaReasoningError("Ollama's response did not include a 'hypotheses' list.")

    try:
        return [
            Hypothesis(
                title=item["title"],
                explanation=item["explanation"],
                supporting_evidence=item["supporting_evidence"],
                contradicting_evidence=item.get("contradicting_evidence", []),
                confidence=item["confidence"],
            )
            for item in hypotheses_raw[:_MAX_HYPOTHESES]
        ]
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise OllamaReasoningError(f"Ollama's response did not match the expected shape: {exc}") from exc


def _describe_timing(body: dict) -> str | None:
    """Where the time went, from the durations Ollama reports (in nanoseconds)."""

    def seconds(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return None
        return value / 1e9

    def count(value: object) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

    parts: list[str] = []
    load = seconds(body.get("load_duration"))
    if load is not None:
        parts.append(f"model load {load:.1f} s")
    read_tokens, read_time = count(body.get("prompt_eval_count")), seconds(body.get("prompt_eval_duration"))
    if read_tokens is not None and read_time is not None:
        parts.append(f"read {read_tokens} tokens in {read_time:.1f} s")
    wrote_tokens, wrote_time = count(body.get("eval_count")), seconds(body.get("eval_duration"))
    if wrote_tokens is not None and wrote_time is not None:
        parts.append(f"wrote {wrote_tokens} tokens in {wrote_time:.1f} s")

    return f"AI timing: {', '.join(parts)}." if parts else None


def _build_user_prompt(problem_description: str, evidence: list[ToolResult]) -> str:
    # Web research is deliberately not sent. A cause is only kept if it cites
    # numbers from EVIDENCE (see app.reasoning.grounding), which research text
    # can never supply, so sending it only made the model read ~400 more
    # tokens on every call. The research still appears, with its sources, in
    # the report.
    return (
        f'PROBLEM REPORTED BY THE USER:\n"{problem_description}"\n\n'
        "ALREADY FOUND by Sherlock's rule-based checks (do not repeat these):\n"
        f"{_format_already_found(evidence)}\n\n"
        "EVIDENCE (the only facts you may reference; nothing outside this section is real):\n"
        f"{_format_evidence(evidence)}\n\n"
        "Respond with the JSON object only."
    )


def _format_already_found(evidence: list[ToolResult]) -> str:
    signals = detect_signals(evidence)
    if not signals:
        return "(Nothing.)"
    return "\n".join(f"- {signal.title}: {signal.supporting_evidence[0]}" for signal in signals)


def _format_evidence(evidence: list[ToolResult]) -> str:
    if not evidence:
        return "(No evidence was successfully collected.)"
    return "\n".join(f"- {result.tool_name}: {json.dumps(result.payload)}" for result in evidence)
