"""Quality rules every baseline recommendation must meet.

Before, each recommendation reused one sentence as its title, its only step,
and (with the finding's explanation pasted in as the reason) its description,
and every one promised "this should help reduce or resolve the contributing
factor", even a diagnostic step such as "try another device". These tests run
every finding Sherlock can produce through the real reasoner so a new finding
cannot slip back into that pattern.
"""

from datetime import datetime, timezone

import pytest

from app.models.investigation_plan import InvestigationPlan
from app.models.investigation_report import Confidence
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.baseline_reasoner import BaselineReasoner
from app.reasoning.signals import detect_signals


def ev(name, payload):
    return ToolResult(tool_name=name, status=ToolStatus.SUCCESS, collected_at=datetime.now(timezone.utc), payload=payload)


HEALTHY_DEVICE = {"name": "Realtek Audio", "status": "OK", "error_code": 0}

# One scenario per kind of finding Sherlock can produce.
SCENARIOS = {
    "disk": [ev("disk", {"volumes": [{"mountpoint": "C:\\", "usage_percent": 93.0, "free_gb": 12.0}]})],
    "memory": [ev("memory", {"usage_percent": 92.0})],
    "startup": [ev("startup", {"total_entries": 14})],
    "wifi_disconnected": [ev("wifi", {"connected": False})],
    "wifi_weak": [ev("wifi", {"connected": True, "signal_percent": 15, "link_speed_mbps": 300.0})],
    "wifi_slow_link": [ev("wifi", {"connected": True, "signal_percent": 80, "link_speed_mbps": 20.0})],
    "network_portal": [ev("network", {"response_ok": False, "first_byte_ms": 40.0, "dns_ms": 5.0, "attempted": 3, "failed_samples": 0})],
    "network_flaky": [ev("network", {"response_ok": True, "first_byte_ms": 40.0, "dns_ms": 5.0, "attempted": 3, "failed_samples": 1})],
    "network_slow": [ev("network", {"response_ok": True, "first_byte_ms": 1900.0, "dns_ms": 5.0, "attempted": 3, "failed_samples": 0})],
    "network_dns": [ev("network", {"response_ok": True, "first_byte_ms": 40.0, "dns_ms": 700.0, "attempted": 3, "failed_samples": 0})],
    "audio_service": [ev("audio", {"device_count": 1, "audio_service_status": "stopped", "devices": [HEALTHY_DEVICE]})],
    "audio_none": [ev("audio", {"device_count": 0, "audio_service_status": "running", "devices": []})],
    "audio_disabled": [ev("audio", {"device_count": 1, "audio_service_status": "running", "devices": [{"name": "USB Headset", "status": "Error", "error_code": 22}]})],
    "audio_driver": [ev("audio", {"device_count": 1, "audio_service_status": "running", "devices": [{"name": "USB Headset", "status": "Error", "error_code": 28}]})],
    "audio_status": [ev("audio", {"device_count": 1, "audio_service_status": "running", "devices": [{"name": "USB Headset", "status": "Degraded", "error_code": 0}]})],
    "battery": [ev("battery", {"percent": 9.0, "plugged": False})],
    "temperature": [ev("temperature", {"source": "psutil", "current_temperature_c": 97.0})],
}


def report_for(evidence):
    plan = InvestigationPlan(problem_description="p", tools_to_execute=[], matched_keywords=[], created_at=datetime.now(timezone.utc))
    return BaselineReasoner().investigate("c1", "something is wrong", plan, evidence, [])


@pytest.fixture(params=sorted(SCENARIOS))
def scenario(request):
    return request.param, SCENARIOS[request.param]


def test_every_finding_produces_a_recommendation(scenario):
    name, evidence = scenario
    assert detect_signals(evidence), f"{name}: scenario no longer triggers a finding"
    assert report_for(evidence).recommendations, f"{name}: finding has no recommendation"


def test_title_is_a_short_action_not_a_pasted_sentence(scenario):
    for rec in report_for(scenario[1]).recommendations:
        assert len(rec.title) <= 70, rec.title
        assert not rec.title.endswith("."), rec.title


def test_steps_are_a_real_numbered_path_of_three_to_six(scenario):
    for rec in report_for(scenario[1]).recommendations:
        assert 3 <= len(rec.steps) <= 6, (rec.title, len(rec.steps))
        assert all(step.strip() and len(step) > 10 for step in rec.steps), rec.steps


def test_nothing_is_said_twice_within_a_recommendation(scenario):
    for rec in report_for(scenario[1]).recommendations:
        texts = [rec.title, rec.reason, *rec.steps, rec.expected_result]
        assert len({t.casefold() for t in texts}) == len(texts), f"repeated text in {rec.title!r}"


def test_the_reason_cites_the_measurement_not_the_explanation(scenario):
    report = report_for(scenario[1])
    explanations = {h.explanation for h in report.hypotheses}
    for rec in report.recommendations:
        assert rec.reason.startswith("Based on: "), rec.reason
        assert rec.reason not in explanations


def test_expected_result_is_specific_never_the_old_generic_promise(scenario):
    for rec in report_for(scenario[1]).recommendations:
        assert "reduce or resolve the contributing factor" not in rec.expected_result
        assert rec.expected_result.strip()


def test_the_steps_end_by_checking_the_outcome_not_by_doing_more_changes(scenario):
    # A guided fix must end with a way to tell whether it worked.
    verbs = ("check", "play", "run sherlock", "compare", "see whether", "confirm")
    for rec in report_for(scenario[1]).recommendations:
        assert any(v in rec.steps[-1].casefold() for v in verbs), (rec.title, rec.steps[-1])


def test_nothing_suggests_disabling_security_or_editing_the_registry(scenario):
    banned = ("registry", "regedit", "antivirus", "defender", "firewall", "delete system", "format")
    for rec in report_for(scenario[1]).recommendations:
        text = " ".join([rec.title, *rec.steps]).casefold()
        assert not any(word in text for word in banned), rec.title


# ---- Priority follows the finding, most important first -------------------------------

def test_priority_follows_the_findings_confidence():
    assert report_for(SCENARIOS["wifi_weak"]).recommendations[0].priority == "high"     # signal 15% -> HIGH
    assert report_for(SCENARIOS["startup"]).recommendations[0].priority == "medium"
    assert report_for(SCENARIOS["battery"]).recommendations[0].priority == "low"


def test_recommendations_are_ordered_high_before_medium_before_low():
    evidence = [*SCENARIOS["battery"], *SCENARIOS["startup"], *SCENARIOS["audio_service"]]
    assert [r.priority for r in report_for(evidence).recommendations] == ["high", "medium", "low"]


def test_equal_priorities_keep_the_order_the_findings_were_detected_in():
    evidence = [*SCENARIOS["memory"], *SCENARIOS["startup"]]   # both medium
    assert [r.title for r in report_for(evidence).recommendations] == [
        "Close apps you are not using", "Disable startup apps you do not need",
    ]


# ---- Specific content that must stay correct ---------------------------------------------

def test_disk_guidance_names_the_actual_drive():
    rec = report_for(SCENARIOS["disk"]).recommendations[0]
    assert rec.title == "Free up space on C:\\"
    assert "C:\\" in rec.steps[0] and "C:\\" in rec.expected_result


def test_disabled_audio_device_guidance_names_the_device_and_the_enable_action():
    rec = report_for(SCENARIOS["audio_disabled"]).recommendations[0]
    assert rec.title == "Enable USB Headset"
    assert any("Enable device" in step for step in rec.steps)


def test_a_driver_error_gets_driver_steps_not_enable_steps():
    rec = report_for(SCENARIOS["audio_driver"]).recommendations[0]
    assert rec.title == "Fix the driver for USB Headset"
    assert not any("Enable device" in step for step in rec.steps)


def test_dns_guidance_does_not_tell_managed_networks_to_change_dns():
    rec = report_for(SCENARIOS["network_dns"]).recommendations[0]
    assert "work or school network" in rec.steps[0] and "leave DNS as it is" in rec.steps[0]


def test_a_diagnostic_step_does_not_promise_a_fix():
    rec = report_for(SCENARIOS["network_slow"]).recommendations[0]
    assert rec.title == "Find out whether the network or this PC is slow"
    assert "fixed" not in rec.expected_result.casefold() and "resolve" not in rec.expected_result.casefold()


def test_two_full_drives_get_two_separate_recommendations():
    evidence = [ev("disk", {"volumes": [{"mountpoint": "C:\\", "usage_percent": 93.0}, {"mountpoint": "D:\\", "usage_percent": 91.0}]})]
    assert [r.title for r in report_for(evidence).recommendations] == ["Free up space on C:\\", "Free up space on D:\\"]


def test_the_same_action_from_two_findings_is_listed_once():
    # Two weak-signal-style findings never duplicate an identical action.
    titles = [r.title for r in report_for([*SCENARIOS["wifi_weak"], *SCENARIOS["wifi_weak"]]).recommendations]
    assert len(titles) == len(set(titles))


def test_a_finding_without_guidance_still_yields_a_usable_recommendation():
    from app.reasoning.baseline_reasoner import _recommendations_from_signals
    from app.reasoning.signals import Signal

    bare = Signal(title="T", explanation="E", supporting_evidence=["Fact: 5."], confidence=Confidence.MEDIUM,
                  research_query="q", recommendation="Do the one thing.")
    (rec,) = _recommendations_from_signals([bare])

    assert rec.title == "Do the one thing." and rec.steps == ["Do the one thing."]
    assert "Re-run Sherlock" in rec.expected_result
