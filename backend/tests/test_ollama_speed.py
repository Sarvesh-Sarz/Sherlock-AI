"""What we ask the local model for, and how we report where the time went.

A small model on a CPU writes a handful of tokens per second, so request size
is the main thing that decides how long an investigation takes. These tests
keep the request small and well-formed, and fail if it quietly grows back.
"""

import json
from datetime import datetime, timezone

import pytest

from app.models.investigation_plan import InvestigationPlan
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning import ollama_reasoner
from app.reasoning.ollama_reasoner import OllamaReasoner, _describe_timing, _parse_hypotheses


class Resp:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def ev(name, payload, status=ToolStatus.SUCCESS):
    return ToolResult(tool_name=name, status=status, collected_at=datetime.now(timezone.utc), payload=payload)


WEAK_WIFI = ev("wifi", {"connected": True, "signal_percent": 18, "link_speed_mbps": 150.0})
GOOD = {"hypotheses": [{"title": "t", "explanation": "e", "supporting_evidence": ["Signal 18%"], "confidence": "low"}]}


def capture(monkeypatch, content=None, extra=None):
    """Replace httpx.post; return the dict that records what was sent."""
    sent = {}

    def fake(url, json=None, timeout=None, **kw):
        sent.update(url=url, json=json, timeout=timeout)
        body = {"message": {"content": __import__("json").dumps(content if content is not None else GOOD)}}
        body.update(extra or {})
        return Resp(body)

    monkeypatch.setattr("app.reasoning.ollama_reasoner.httpx.post", fake)
    return sent


def investigate(evidence=(WEAK_WIFI,)):
    plan = InvestigationPlan(problem_description="p", tools_to_execute=[], matched_keywords=[], created_at=datetime.now(timezone.utc))
    return OllamaReasoner("http://localhost:11434", "qwen2.5:1.5b", 30.0).investigate("c1", "my wifi is slow", plan, list(evidence), [])


# ---- The request is small and bounded ----------------------------------------------

def test_the_request_bounds_how_much_the_model_may_write(monkeypatch):
    sent = capture(monkeypatch)
    investigate()
    body = sent["json"]

    assert body["stream"] is False
    assert body["options"]["temperature"] == 0                 # deterministic analysis, not creative writing
    assert 0 < body["options"]["num_predict"] <= 600           # cut off a rambling model
    assert body["options"]["num_ctx"] >= 4096                  # the instructions cannot be pushed out of context
    assert body["keep_alive"]                                  # the model stays loaded between investigations


def test_the_model_is_only_asked_for_hypotheses(monkeypatch):
    sent = capture(monkeypatch)
    investigate()
    schema = sent["json"]["format"]

    assert schema["required"] == ["hypotheses"]
    assert set(schema["properties"]) == {"hypotheses"}         # no summary, recommendations or confidence
    assert schema["properties"]["hypotheses"]["maxItems"] == 3
    item = schema["properties"]["hypotheses"]["items"]
    assert item["properties"]["confidence"]["enum"] == ["low", "medium", "high"]


def test_the_instructions_stay_short_and_do_not_ask_for_what_we_discard():
    prompt = ollama_reasoner._SYSTEM_PROMPT
    assert len(prompt) < 2000, "the instructions are sent on every call; keep them short"
    for unwanted in ("recommendation", "steps", "expected_result", "summary"):
        assert unwanted not in prompt.casefold(), f"the model should not be asked for {unwanted!r}"


def test_the_instructions_still_carry_the_rules_that_matter():
    prompt = ollama_reasoner._SYSTEM_PROMPT
    assert "quote a real number" in prompt
    assert "ALREADY FOUND" in prompt
    assert '{"hypotheses": []}' in prompt                      # permission to find nothing
    assert "never state a cause as fact" in prompt.casefold()


# ---- It is told what the rules already found ------------------------------------------

def test_rule_based_findings_are_listed_so_the_model_does_not_repeat_them(monkeypatch):
    sent = capture(monkeypatch)
    investigate()
    user = sent["json"]["messages"][1]["content"]

    assert "ALREADY FOUND" in user
    assert "Wi-Fi signal is weak: Wi-Fi signal strength: 18%." in user


def test_nothing_found_is_stated_plainly(monkeypatch):
    sent = capture(monkeypatch)
    investigate([ev("wifi", {"connected": True, "signal_percent": 95, "link_speed_mbps": 400.0})])
    assert "(Nothing.)" in sent["json"]["messages"][1]["content"]


def test_a_failed_tool_contributes_neither_evidence_nor_findings_to_the_prompt(monkeypatch):
    sent = capture(monkeypatch)
    investigate([ev("wifi", {"error": "boom", "signal_percent": 5}, ToolStatus.ERROR)])
    user = sent["json"]["messages"][1]["content"]

    assert "boom" not in user and "signal is weak" not in user.casefold()


# ---- Tolerant of a model that says more than asked -----------------------------------------

def test_extra_fields_a_model_volunteers_are_ignored(monkeypatch):
    verbose = {**GOOD, "summary": "MODEL PROSE", "confidence": "high",
               "recommendations": [{"title": "x", "steps": ["only one"], "priority": "high"}]}
    capture(monkeypatch, verbose)
    report = investigate()

    assert [h.title for h in report.hypotheses] == ["t"]
    assert report.recommendations == [] and "MODEL PROSE" not in report.summary


def test_more_than_three_hypotheses_are_cut_to_three():
    many = {"hypotheses": [{"title": f"h{i}", "explanation": "e", "supporting_evidence": ["x 1"], "confidence": "low"} for i in range(6)]}
    assert len(_parse_hypotheses(json.dumps(many))) == 3


def test_contradicting_evidence_is_optional():
    (h,) = _parse_hypotheses(json.dumps(GOOD))
    assert h.contradicting_evidence == []


# ---- Where the time went ------------------------------------------------------------------------

NS = 1_000_000_000


def test_timing_is_reported_in_plain_units():
    text = _describe_timing({
        "load_duration": 0.4 * NS, "prompt_eval_count": 812, "prompt_eval_duration": 6.2 * NS,
        "eval_count": 156, "eval_duration": 12.1 * NS,
    })
    assert text == "AI timing: model load 0.4 s, read 812 tokens in 6.2 s, wrote 156 tokens in 12.1 s."


def test_partial_timing_reports_only_what_is_known():
    assert _describe_timing({"eval_count": 40, "eval_duration": 5 * NS}) == "AI timing: wrote 40 tokens in 5.0 s."


@pytest.mark.parametrize("body", [{}, {"load_duration": None}, {"load_duration": "fast"}, {"load_duration": True}, {"load_duration": -5}, {"eval_count": 10}])
def test_missing_or_nonsense_timing_is_omitted_not_invented(body):
    assert _describe_timing(body) is None


def test_the_report_carries_the_timing(monkeypatch):
    capture(monkeypatch, extra={"load_duration": 1 * NS, "eval_count": 100, "eval_duration": 10 * NS})
    assert "wrote 100 tokens in 10.0 s" in investigate().ai_timing


def test_a_response_without_timing_gives_no_timing(monkeypatch):
    capture(monkeypatch)
    assert investigate().ai_timing is None


# ---- Web research is not sent to the model ---------------------------------------------

def test_research_text_is_not_sent_to_the_model_but_is_kept_in_the_report(monkeypatch):
    from app.models.research_result import ResearchResult

    sent = capture(monkeypatch)
    plan = InvestigationPlan(problem_description="p", tools_to_execute=[], matched_keywords=[], created_at=datetime.now(timezone.utc))
    source = ResearchResult(
        title="Fix Wi-Fi in Windows", url="https://example.com/wifi", snippet="UNIQUE-SNIPPET-TEXT " * 20,
        source="example.com", retrieved_at=datetime.now(timezone.utc),
    )
    report = OllamaReasoner("http://localhost:11434", "m", 30.0).investigate("c1", "my wifi is slow", plan, [WEAK_WIFI], [source])

    user = sent["json"]["messages"][1]["content"]
    assert "UNIQUE-SNIPPET-TEXT" not in user and "Fix Wi-Fi in Windows" not in user and "RESEARCH" not in user
    assert "RESEARCH" not in ollama_reasoner._SYSTEM_PROMPT
    assert report.research_sources == [source]               # still shown, with its source, in the report
    assert report.research_notice is None


# ---- The prompt must not contain values the model can copy ----------------------------------

import re


def test_the_prompt_contains_no_example_measurements_a_small_model_could_copy():
    # A real run copied "Signal strength: 62%" straight out of the prompt's own
    # example instead of reading the evidence. Placeholders only.
    prompt = ollama_reasoner._SYSTEM_PROMPT
    concrete = re.findall(r"\d+(?:\.\d+)?\s?(?:%|ms|mbps|gb|mb|ghz|°c?)", prompt, flags=re.IGNORECASE)
    assert concrete == [], f"example values in the prompt: {concrete}"


def test_a_model_that_echoes_the_prompts_own_example_never_gets_a_cause_through(monkeypatch):
    prompt = ollama_reasoner._SYSTEM_PROMPT
    example = re.search(r'"supporting_evidence": (\[.*?\])', prompt).group(1)
    echoed = {"hypotheses": [{"title": "Copied example", "explanation": "e", "supporting_evidence": json.loads(example), "confidence": "high"}]}
    capture(monkeypatch, echoed)

    report = investigate()
    assert report.hypotheses == []
    assert report.review_notes and "Copied example" in report.review_notes[0]


def test_the_format_line_uses_placeholders():
    assert "<what it measures>" in ollama_reasoner._SYSTEM_PROMPT
    assert "<the number, copied from EVIDENCE>" in ollama_reasoner._SYSTEM_PROMPT
