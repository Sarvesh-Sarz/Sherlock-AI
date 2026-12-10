"""What the user sees when the local AI cannot be used.

A raw "[WinError 10061] No connection could be made because the target machine
actively refused it" tells nobody what to do. Each failure should say what is
actually wrong and what to try, and "Ollama is not running" should fail fast.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app.core.config import Settings
from app.models.investigation_plan import InvestigationPlan
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.baseline_reasoner import BaselineReasoner
from app.reasoning.hybrid_reasoner import HybridReasoner, _short
from app.reasoning.ollama_reasoner import OllamaReasoner, OllamaReasoningError

MODEL = "qwen2.5:1.5b"
URL = "http://127.0.0.1:11434"
WIFI = ToolResult(tool_name="wifi", status=ToolStatus.SUCCESS, collected_at=datetime.now(timezone.utc),
                  payload={"connected": True, "signal_percent": 18, "link_speed_mbps": 150.0})


def plan():
    return InvestigationPlan(problem_description="p", tools_to_execute=[], matched_keywords=[], created_at=datetime.now(timezone.utc))


def raising(monkeypatch, exc):
    def fake(*args, **kwargs):
        raise exc
    monkeypatch.setattr("app.reasoning.ollama_reasoner.httpx.post", fake)


def ollama(timeout=30.0):
    return OllamaReasoner(URL, MODEL, timeout)


def message_for(monkeypatch, exc, timeout=30.0):
    raising(monkeypatch, exc)
    with pytest.raises(OllamaReasoningError) as caught:
        ollama(timeout).investigate("c1", "p", plan(), [WIFI], [])
    return str(caught.value)


# ---- Each failure says what is wrong and what to do --------------------------------------

def test_ollama_not_running_says_so_and_how_to_fix_it(monkeypatch):
    # The real Windows case: WinError 10061, surfaced by httpx as ConnectError.
    text = message_for(monkeypatch, httpx.ConnectError("[WinError 10061] No connection could be made because the target machine actively refused it"))
    assert text == f"Ollama is not running at {URL}. Start Ollama and try again."
    assert "WinError" not in text


def test_a_connect_timeout_is_also_not_running(monkeypatch):
    assert "not running" in message_for(monkeypatch, httpx.ConnectTimeout("timed out"))


def test_a_slow_model_says_how_long_it_waited(monkeypatch):
    text = message_for(monkeypatch, httpx.ReadTimeout("read timed out"), timeout=45.0)
    assert "did not answer within 45 seconds" in text and MODEL in text


def test_a_missing_model_gives_the_exact_command_to_install_it(monkeypatch):
    response = httpx.Response(404, request=httpx.Request("POST", f"{URL}/api/chat"))
    text = message_for(monkeypatch, httpx.HTTPStatusError("404", request=response.request, response=response))
    assert text == f"Ollama does not have the model '{MODEL}'. Install it with: ollama pull {MODEL}"


def test_other_server_errors_keep_their_detail(monkeypatch):
    response = httpx.Response(500, request=httpx.Request("POST", f"{URL}/api/chat"))
    text = message_for(monkeypatch, httpx.HTTPStatusError("boom 500", request=response.request, response=response))
    assert "boom 500" in text and URL in text and MODEL in text


# ---- It fails fast ----------------------------------------------------------------------------

def test_the_connect_timeout_is_short_but_the_thinking_timeout_is_long(monkeypatch):
    seen = {}
    monkeypatch.setattr("app.reasoning.ollama_reasoner.httpx.post", lambda *a, **k: seen.update(k) or (_ for _ in ()).throw(httpx.ConnectError("x")))
    with pytest.raises(OllamaReasoningError):
        ollama(timeout=120.0).investigate("c1", "p", plan(), [WIFI], [])

    timeout = seen["timeout"]
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.connect == 2.0
    assert timeout.read == 120.0


def test_the_connect_timeout_never_exceeds_the_overall_timeout(monkeypatch):
    seen = {}
    monkeypatch.setattr("app.reasoning.ollama_reasoner.httpx.post", lambda *a, **k: seen.update(k) or (_ for _ in ()).throw(httpx.ConnectError("x")))
    with pytest.raises(OllamaReasoningError):
        ollama(timeout=1.0).investigate("c1", "p", plan(), [WIFI], [])
    assert seen["timeout"].connect == 1.0


def test_the_default_address_avoids_the_windows_ipv6_delay():
    assert Settings().ollama_base_url == "http://127.0.0.1:11434"
    assert "localhost" not in Settings().ollama_base_url


def test_the_example_env_file_uses_the_same_address():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text()
    assert "SHERLOCK_OLLAMA_BASE_URL=http://127.0.0.1:11434" in text


# ---- What the user finally reads in the report ------------------------------------------------------

def test_the_report_note_is_readable_and_the_rule_based_findings_still_appear(monkeypatch):
    raising(monkeypatch, httpx.ConnectError("[WinError 10061] refused"))
    report = HybridReasoner(BaselineReasoner(), ollama()).investigate("c1", "my wifi is slow", plan(), [WIFI], [])

    assert [h.title for h in report.hypotheses] == ["Wi-Fi signal is weak"]            # the floor held
    assert report.review_notes == [
        f"The AI model could not be used (Ollama is not running at {URL}. Start Ollama and try again.), "
        "so this report uses rule-based checks only."
    ]


def test_long_messages_are_shortened_at_a_word_boundary_not_mid_word():
    text = _short(RuntimeError("No connection could be made because the target machine actively refused it " * 4), limit=60)
    assert text.endswith("...")
    assert not text[:-3].endswith(("becau", "mach", "actively r"))      # never ends on half a word
    assert text[:-3].split()[-1] in {"No", "connection", "could", "be", "made", "because", "the", "target", "machine", "actively", "refused", "it"}


def test_short_messages_are_left_alone():
    assert _short(RuntimeError("Ollama is not running."), limit=200) == "Ollama is not running."
