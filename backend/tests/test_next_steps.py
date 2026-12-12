"""What Sherlock tells the person when every measurement looks healthy but they
still have a problem.

Before, that report had no recommendations at all, so there was nothing to try
and no troubleshooting to start. These are not fixes (nothing is known to be
broken): they are the steps that separate "this PC" from "the network" and
catch a fault that a check made at a good moment cannot show.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.models.investigation_plan import InvestigationPlan
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.baseline_reasoner import BaselineReasoner
from app.reasoning.hybrid_reasoner import HybridReasoner


def ev(name, payload, status=ToolStatus.SUCCESS):
    return ToolResult(tool_name=name, status=status, collected_at=datetime.now(timezone.utc), payload=payload)


WIFI_OK = ev("wifi", {"connected": True, "signal_percent": 62, "link_speed_mbps": 200.0})
NET_OK = ev("network", {"attempted": 3, "failed_samples": 0, "dns_ms": 2.8, "first_byte_ms": 124.1, "response_ok": True})
HEALTHY = [WIFI_OK, NET_OK]

NOT_WORKING = "my wifi is not working"
SLOW = "my wifi speed is only 6 mbps"


def plan():
    return InvestigationPlan(problem_description="p", tools_to_execute=[], matched_keywords=[], created_at=datetime.now(timezone.utc))


def report(complaint, evidence):
    return BaselineReasoner().investigate("c1", complaint, plan(), evidence, [])


def recs(complaint, evidence):
    return report(complaint, evidence).recommendations


# ---- The two situations ----------------------------------------------------------------

def test_a_problem_that_cannot_be_reproduced_gets_catch_it_steps():
    (rec,) = recs(NOT_WORKING, HEALTHY)

    assert rec.title == "Catch the problem while it is happening"
    assert rec.reason == "Based on: Wi-Fi connected at 62% signal and the internet check succeeded (first response in 124 ms)."
    assert rec.steps[0].startswith("Run Sherlock again the moment the problem happens")
    assert any("another device" in step for step in rec.steps)
    assert rec.priority == "medium"


def test_a_speed_complaint_gets_steps_that_separate_this_pc_from_the_network():
    (rec,) = recs(SLOW, HEALTHY)

    assert rec.title == "Find out whether the slowness is on your network or beyond it"
    assert rec.reason == "Based on: Wi-Fi signal 62% and link rate 200 Mbps, both healthy."
    assert "fast.com" in rec.steps[0]
    assert "another device on the same network" in rec.steps[1]
    assert "work or school network, ask IT" in rec.steps[2]


def test_a_speed_complaint_does_not_need_the_internet_check_to_get_next_steps():
    assert len(recs(SLOW, [WIFI_OK])) == 1
    assert len(recs(SLOW, [WIFI_OK, ev("network", {"error": "timed out"}, ToolStatus.ERROR)])) == 1


# ---- Quality: same rules as every other recommendation ----------------------------------

@pytest.fixture(params=[(NOT_WORKING, HEALTHY), (SLOW, HEALTHY)], ids=["not_reproduced", "speed"])
def rec(request):
    (item,) = recs(*request.param)
    return item


def test_next_steps_meet_the_recommendation_quality_rules(rec):
    assert len(rec.title) <= 70 and not rec.title.endswith(".")
    assert 3 <= len(rec.steps) <= 6 and all(len(step) > 10 for step in rec.steps)
    texts = [rec.title, rec.reason, *rec.steps, rec.expected_result]
    assert len({t.casefold() for t in texts}) == len(texts)
    assert rec.reason.startswith("Based on: ")
    assert "reduce or resolve the contributing factor" not in rec.expected_result


def test_next_steps_end_by_checking_the_outcome(rec):
    assert any(v in rec.steps[-1].casefold() for v in ("check", "play", "run sherlock", "compare", "see whether", "confirm"))


def test_next_steps_never_promise_a_fix_or_touch_security_settings(rec):
    text = " ".join([rec.title, *rec.steps, rec.expected_result]).casefold()
    assert "fix" not in text and "resolve" not in text
    assert not any(word in text for word in ("registry", "regedit", "antivirus", "defender", "firewall", "format"))


# ---- When they must NOT appear ------------------------------------------------------------

def test_nothing_is_added_for_a_complaint_that_is_not_about_the_connection():
    assert recs("my laptop is slow", HEALTHY) == []


def test_nothing_is_added_from_a_failed_wifi_reading():
    failed = ev("wifi", {"connected": True, "signal_percent": 95, "link_speed_mbps": 400.0}, ToolStatus.ERROR)
    assert recs(NOT_WORKING, [failed, NET_OK]) == []


def test_not_reproduced_needs_the_internet_check_to_have_succeeded():
    assert recs(NOT_WORKING, [WIFI_OK]) == []
    assert recs(NOT_WORKING, [WIFI_OK, ev("network", {"error": "x"}, ToolStatus.ERROR)]) == []


def test_a_real_finding_replaces_the_generic_next_steps():
    weak = ev("wifi", {"connected": True, "signal_percent": 18, "link_speed_mbps": 150.0})
    found = recs(NOT_WORKING, [weak, NET_OK])
    assert [r.title for r in found] == ["Improve the Wi-Fi signal"]       # specific guidance, not the generic one


def test_an_unhealthy_internet_check_is_a_finding_not_a_next_step():
    slow = ev("network", {"attempted": 3, "failed_samples": 0, "dns_ms": 5.0, "first_byte_ms": 1900.0, "response_ok": True})
    assert [r.title for r in recs(NOT_WORKING, [WIFI_OK, slow])] == ["Find out whether the network or this PC is slow"]


def test_the_summary_and_the_steps_cite_the_same_numbers():
    r = report(NOT_WORKING, HEALTHY)
    assert "62% signal" in r.summary and "124 ms" in r.summary
    assert "62% signal" in r.recommendations[0].reason and "124 ms" in r.recommendations[0].reason


# ---- Still there when the AI is involved ---------------------------------------------------

class SilentAI:
    def investigate(self, *args, **kwargs):
        return BaselineReasoner().investigate(*args, **kwargs).model_copy(update={"recommendations": []})


class DownAI:
    def investigate(self, *args, **kwargs):
        raise ConnectionError("Ollama is not running")


def test_next_steps_survive_an_ai_that_says_nothing():
    final = HybridReasoner(BaselineReasoner(), SilentAI()).investigate("c1", NOT_WORKING, plan(), HEALTHY, [])
    assert [r.title for r in final.recommendations] == ["Catch the problem while it is happening"]


def test_next_steps_survive_an_unavailable_ai():
    final = HybridReasoner(BaselineReasoner(), DownAI()).investigate("c1", NOT_WORKING, plan(), HEALTHY, [])
    assert [r.title for r in final.recommendations] == ["Catch the problem while it is happening"]


# ---- The whole path the person uses: investigate, then press "Troubleshoot" ---------------------

def test_the_troubleshoot_button_works_on_a_report_with_no_findings(client: TestClient, monkeypatch):
    from app.tools import network, wifi

    monkeypatch.setattr(wifi, "_collect", lambda: {"connected": True, "ssid": "X", "signal_percent": 62, "link_speed_mbps": 200.0,
                                                    "interface": "Wi-Fi", "radio_type": "802.11ac", "authentication": "WPA2-Enterprise"})
    monkeypatch.setattr(network, "_collect", lambda: {"host": "h", "attempted": 3, "successful": 3, "failed_samples": 0,
                                                       "dns_ms": 2.8, "connect_ms": 4.6, "first_byte_ms": 124.1, "response_ok": True})

    case = client.post("/investigation/start", json={"problem_description": NOT_WORKING}).json()
    assert case["report"]["hypotheses"] == []                                   # nothing is wrong...
    (rec,) = case["report"]["recommendations"]                                 # ...but there is still something to try
    assert rec["title"] == "Catch the problem while it is happening"

    started = client.post(f"/investigation/{case['case_id']}/troubleshooting/start", json={"recommendation_index": 0})
    assert started.status_code == 201
    for _ in rec["steps"]:
        answered = client.post(f"/investigation/{case['case_id']}/troubleshooting/answer", json={"result": "done"})
        assert answered.status_code == 200
    assert answered.json()["status"] == "resolved"
