"""Measuring again: what changed since the first check.

The rule that matters most: a tool that could not be measured again is unknown,
never "cleared". A missing reading is not a healthy one.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.models.investigation import Investigation
from app.models.recheck import RecheckOutcome as O
from app.models.recheck import RecheckStatus as S
from app.models.tool_result import ToolResult, ToolStatus
from app.reasoning.recheck import build_recheck
from app.reasoning.signals import detect_signals
from app.repositories.investigation_repository import InMemoryInvestigationRepository
from app.repositories.sqlite_investigation_repository import SqliteInvestigationRepository
from app.services.investigation_service import CaseNotFoundError, InvestigationService, NothingToRecheckError


def ev(name, payload, status=ToolStatus.SUCCESS):
    return ToolResult(tool_name=name, status=status, collected_at=datetime.now(timezone.utc), payload=payload)


def wifi(signal, speed=300.0):
    return ev("wifi", {"connected": True, "signal_percent": signal, "link_speed_mbps": speed})


def failed(name):
    return ev(name, {"error": "could not be measured"}, ToolStatus.ERROR)


def statuses(recheck):
    return {item.title: item.status for item in recheck.items}


WEAK, GOOD = wifi(18), wifi(85)
WEAK_TITLE = "Wi-Fi signal is weak"


# ---- Findings remember which tool raised them ------------------------------------------------

def test_each_finding_records_the_tool_that_raised_it():
    found = detect_signals([wifi(18), ev("memory", {"usage_percent": 95.0})])
    assert {s.title: s.tool for s in found}["Wi-Fi signal is weak"] == "wifi"
    assert {s.tool for s in found} == {"wifi", "memory"}


# ---- The comparison -----------------------------------------------------------------------------

def test_a_finding_that_is_gone_is_no_longer_detected():
    r = build_recheck([WEAK], [GOOD])
    assert statuses(r) == {WEAK_TITLE: S.CLEARED}
    assert r.outcome == O.CLEARED
    assert r.items[0].before == "Wi-Fi signal strength: 18%." and r.items[0].after is None
    assert "No longer detected: Wi-Fi signal is weak." in r.summary
    assert "does not prove every symptom is gone" in r.summary


def test_a_finding_that_remains_shows_both_readings():
    r = build_recheck([WEAK], [wifi(24)])
    (item,) = r.items
    assert item.status == S.STILL_PRESENT
    assert (item.before, item.after) == ("Wi-Fi signal strength: 18%.", "Wi-Fi signal strength: 24%.")
    assert r.outcome == O.STILL_PRESENT
    assert "Still detected" in r.summary and "does not prove" not in r.summary


def test_some_cleared_and_some_remaining_is_partly_cleared():
    before = [WEAK, ev("memory", {"usage_percent": 95.0})]
    after = [GOOD, ev("memory", {"usage_percent": 94.0})]
    r = build_recheck(before, after)
    assert r.outcome == O.PARTLY_CLEARED
    assert sorted(statuses(r).values(), key=str) == sorted([S.CLEARED, S.STILL_PRESENT], key=str)


def test_nothing_before_and_nothing_now():
    r = build_recheck([GOOD], [GOOD])
    assert r.outcome == O.NOTHING_FLAGGED and r.items == []
    assert "while it is happening" in r.summary


def test_a_problem_caught_the_second_time_is_a_new_finding():
    # The "catch it while it is happening" case: healthy at first, broken now.
    r = build_recheck([GOOD], [WEAK])
    assert r.outcome == O.NEW_FINDINGS
    assert statuses(r) == {WEAK_TITLE: S.NEW}
    assert r.items[0].before is None and r.items[0].after == "Wi-Fi signal strength: 18%."
    assert "found something new" in r.summary


def test_an_old_finding_clearing_while_a_new_one_appears_is_reported_as_new_findings():
    r = build_recheck([WEAK], [GOOD, ev("memory", {"usage_percent": 95.0})])
    assert r.outcome == O.NEW_FINDINGS
    assert "No longer detected: Wi-Fi signal is weak." in r.summary and "New since the first check" in r.summary


# ---- Unknown is never "cleared" -----------------------------------------------------------------------

def test_a_tool_that_failed_to_measure_again_is_unknown_not_cleared():
    r = build_recheck([WEAK], [failed("wifi")])
    assert statuses(r) == {WEAK_TITLE: S.UNKNOWN}
    assert r.outcome == O.COULD_NOT_VERIFY
    assert "could not measure again" in r.summary and "wifi" in r.summary


def test_a_tool_missing_from_the_new_evidence_is_unknown_not_cleared():
    assert build_recheck([WEAK], []).outcome == O.COULD_NOT_VERIFY


def test_a_healthy_looking_payload_from_a_failed_tool_does_not_clear_anything():
    # Only the status can stop this: the values themselves are perfect.
    r = build_recheck([WEAK], [ev("wifi", {"connected": True, "signal_percent": 99, "link_speed_mbps": 400.0}, ToolStatus.ERROR)])
    assert r.outcome == O.COULD_NOT_VERIFY


def test_unknown_and_cleared_together_are_partly_cleared_not_cleared():
    before = [WEAK, ev("memory", {"usage_percent": 95.0})]
    r = build_recheck(before, [GOOD, failed("memory")])
    assert r.outcome == O.PARTLY_CLEARED
    assert sorted(status.value for status in statuses(r).values()) == ["cleared", "unknown"]


def test_unknown_and_still_present_is_still_present():
    before = [WEAK, ev("memory", {"usage_percent": 95.0})]
    assert build_recheck(before, [wifi(20), failed("memory")]).outcome == O.STILL_PRESENT


def test_the_summary_lists_what_could_not_be_measured_again():
    before = [WEAK, ev("memory", {"usage_percent": 95.0})]
    assert "Could not be measured again" in build_recheck(before, [GOOD, failed("memory")]).summary


# ---- The re-check records what it measured -----------------------------------------------------------------

def test_the_new_evidence_is_kept_failures_included():
    after = [GOOD, failed("network")]
    r = build_recheck([WEAK], after)
    assert [e.tool_name for e in r.evidence] == ["wifi", "network"]
    assert r.evidence[1].status == ToolStatus.ERROR


def test_two_full_drives_are_tracked_separately():
    disk = lambda c, d: ev("disk", {"volumes": [{"mountpoint": "C:\\", "usage_percent": c}, {"mountpoint": "D:\\", "usage_percent": d}]})
    r = build_recheck([disk(93.0, 92.0)], [disk(50.0, 91.0)])
    assert sorted(statuses(r).values(), key=str) == sorted([S.CLEARED, S.STILL_PRESENT], key=str)
    assert r.outcome == O.PARTLY_CLEARED


# ---- The service ------------------------------------------------------------------------------------------------

class SpyToolManager:
    def __init__(self, results):
        self.results, self.asked = results, []

    def execute(self, plan):
        self.asked.append(list(plan.tools_to_execute))
        return self.results


def case_with(evidence):
    case = Investigation.new("my wifi is slow")
    for item in evidence:
        case.add_evidence(item)
    return case


def service_for(case, results):
    repo = InMemoryInvestigationRepository()
    repo.add(case)
    spy = SpyToolManager(results)
    return InvestigationService(repository=repo, tool_manager=spy), spy, repo


def test_it_re_runs_exactly_the_tools_the_case_used_once_each_in_order():
    # cpu first, then the follow-ups the evidence called for, and a repeat that must not run twice.
    case = case_with([ev("cpu", {"usage_percent": 93.0}), ev("memory", {"usage_percent": 40.0}), ev("startup", {"total_entries": 3}), ev("cpu", {"usage_percent": 90.0})])
    service, spy, _ = service_for(case, [])
    service.recheck(case.case_id)
    assert spy.asked == [["cpu", "memory", "startup"]]


def test_the_first_check_is_never_altered_and_the_recheck_is_added_to_history():
    case = case_with([WEAK])
    before = (list(case.evidence), case.report, case.status)
    service, _, repo = service_for(case, [GOOD])

    result = service.recheck(case.case_id)
    saved = repo.get(case.case_id)

    assert (list(saved.evidence), saved.report, saved.status) == before
    assert saved.rechecks == [result]
    service.recheck(case.case_id)
    assert len(repo.get(case.case_id).rechecks) == 2


def test_an_unknown_case_is_not_found():
    service, _, _ = service_for(case_with([WEAK]), [])
    with pytest.raises(CaseNotFoundError):
        service.recheck("no-such-case")


def test_a_case_with_no_evidence_has_nothing_to_measure_again():
    service, spy, _ = service_for(case_with([]), [])
    case_id = next(iter(service._repository._cases))
    with pytest.raises(NothingToRecheckError):
        service.recheck(case_id)
    assert spy.asked == []


# ---- Persistence --------------------------------------------------------------------------------------------------

def test_rechecks_survive_a_restart(tmp_path):
    case = case_with([WEAK])
    case.add_recheck(build_recheck([WEAK], [wifi(24)]))
    case.add_recheck(build_recheck([WEAK], [GOOD]))

    first = SqliteInvestigationRepository(tmp_path / "c.db")
    first.add(case)
    first.close()
    loaded = SqliteInvestigationRepository(tmp_path / "c.db").get(case.case_id)

    assert loaded == case
    assert [r.outcome for r in loaded.rechecks] == [O.STILL_PRESENT, O.CLEARED]
    assert loaded.rechecks[0].items[0].after == "Wi-Fi signal strength: 24%."


def test_cases_saved_before_rechecks_existed_still_load(tmp_path):
    # An older stored document has no "rechecks" key at all.
    import json
    repo = SqliteInvestigationRepository(tmp_path / "old.db")
    case = case_with([WEAK])
    repo.add(case)
    row = repo._connection.execute("SELECT data FROM investigations").fetchone()["data"]
    document = json.loads(row); document.pop("rechecks")
    repo._connection.execute("UPDATE investigations SET data = ?", (json.dumps(document),)); repo._connection.commit()
    assert repo.get(case.case_id).rechecks == []


# ---- Through the API ------------------------------------------------------------------------------------------------

@pytest.fixture
def wifi_reading(monkeypatch):
    from app.tools import wifi as wifi_tool

    def set_reading(signal=None, error=None):
        def collect():
            if error:
                raise RuntimeError(error)
            return {"connected": True, "ssid": "Home", "signal_percent": signal, "link_speed_mbps": 300.0,
                    "interface": "Wi-Fi", "radio_type": "802.11ac", "authentication": "WPA2"}
        monkeypatch.setattr(wifi_tool, "_collect", collect)

    return set_reading


def test_fix_it_then_measure_again_through_the_api(client: TestClient, wifi_reading):
    wifi_reading(signal=18)
    case = client.post("/investigation/start", json={"problem_description": "my wifi is slow"}).json()
    assert [h["title"] for h in case["report"]["hypotheses"]] == ["Wi-Fi signal is weak"]

    wifi_reading(signal=85)   # the person moved closer to the router
    response = client.post(f"/investigation/{case['case_id']}/recheck")

    assert response.status_code == 201
    recheck = response.json()
    assert recheck["outcome"] == "cleared"
    assert recheck["items"] == [{"title": "Wi-Fi signal is weak", "status": "cleared", "before": "Wi-Fi signal strength: 18%.", "after": None}]
    assert {e["tool_name"] for e in recheck["evidence"]} == {"wifi", "network"}   # the same tools as the case

    saved = client.get(f"/investigation/{case['case_id']}").json()
    assert len(saved["rechecks"]) == 1
    assert saved["report"] == case["report"]                       # the original report is untouched
    assert saved["evidence"] == case["evidence"]


def test_measuring_again_while_it_is_still_broken_shows_both_readings(client: TestClient, wifi_reading):
    wifi_reading(signal=18)
    case_id = client.post("/investigation/start", json={"problem_description": "my wifi is slow"}).json()["case_id"]
    wifi_reading(signal=22)
    recheck = client.post(f"/investigation/{case_id}/recheck").json()

    assert recheck["outcome"] == "still_present"
    assert (recheck["items"][0]["before"], recheck["items"][0]["after"]) == ("Wi-Fi signal strength: 18%.", "Wi-Fi signal strength: 22%.")


def test_a_tool_that_breaks_during_the_recheck_is_reported_unknown(client: TestClient, wifi_reading):
    wifi_reading(signal=18)
    case_id = client.post("/investigation/start", json={"problem_description": "my wifi is slow"}).json()["case_id"]
    wifi_reading(error="netsh is unavailable")
    recheck = client.post(f"/investigation/{case_id}/recheck").json()

    assert recheck["outcome"] == "could_not_verify"
    assert recheck["items"][0]["status"] == "unknown"


def test_history_accumulates_and_is_newest_last(client: TestClient, wifi_reading):
    wifi_reading(signal=18)
    case_id = client.post("/investigation/start", json={"problem_description": "my wifi is slow"}).json()["case_id"]
    for signal in (22, 85):
        wifi_reading(signal=signal)
        client.post(f"/investigation/{case_id}/recheck")
    history = client.get(f"/investigation/{case_id}").json()["rechecks"]
    assert [r["outcome"] for r in history] == ["still_present", "cleared"]


def test_unknown_case_is_404_over_the_api(client: TestClient):
    assert client.post("/investigation/does-not-exist/recheck").status_code == 404


def test_a_case_with_no_evidence_is_409_over_the_api(client: TestClient):
    from app.api.deps import get_investigation_repository

    case = case_with([])
    get_investigation_repository().add(case)
    response = client.post(f"/investigation/{case.case_id}/recheck")
    assert response.status_code == 409 and "nothing to measure again" in response.json()["detail"]
