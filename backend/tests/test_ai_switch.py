"""The AI on/off switch, and a guard that every library the app imports is declared."""

import ast
import sys
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_investigation_repository, get_reasoner
from app.core.config import Settings, get_settings
from app.main import create_app
from app.reasoning.baseline_reasoner import BaselineReasoner
from app.reasoning.hybrid_reasoner import HybridReasoner

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def configured(monkeypatch):
    """Rebuild the cached settings and reasoner around an environment change, then restore them."""

    def apply(value):
        monkeypatch.setenv("SHERLOCK_AI_ENABLED", value)
        for cached in (get_settings, get_reasoner, get_investigation_repository):
            cached.cache_clear()

    yield apply
    monkeypatch.undo()
    for cached in (get_settings, get_reasoner, get_investigation_repository):
        cached.cache_clear()


# ---- The switch ---------------------------------------------------------------------

def test_the_ai_is_on_by_default():
    assert Settings().ai_enabled is True
    assert isinstance(get_reasoner(), HybridReasoner)


@pytest.mark.parametrize("value", ["false", "False", "0", "no", "off"])
def test_turning_it_off_uses_only_the_rule_based_checks(configured, value):
    configured(value)
    assert isinstance(get_reasoner(), BaselineReasoner)


@pytest.mark.parametrize("value", ["true", "1", "yes", "on"])
def test_turning_it_on_explicitly_keeps_the_hybrid(configured, value):
    configured(value)
    assert isinstance(get_reasoner(), HybridReasoner)


def test_with_the_ai_off_no_call_to_ollama_is_ever_made(configured, monkeypatch):
    calls = []
    monkeypatch.setattr("app.reasoning.ollama_reasoner.httpx.post", lambda *a, **k: calls.append(a) or pytest.fail("Ollama was called"))
    configured("false")

    body = TestClient(create_app()).post("/investigation/start", json={"problem_description": "my laptop is slow"}).json()

    assert calls == []
    assert body["status"] == "resolved"
    assert body["report"]["reasoning_method"] == "deterministic_baseline"
    assert not any("AI model could not be used" in note for note in body["report"]["review_notes"])  # not an error, a choice


def test_with_the_ai_on_but_unreachable_the_report_says_so(configured):
    configured("true")  # conftest makes Ollama unreachable
    body = TestClient(create_app()).post("/investigation/start", json={"problem_description": "my laptop is slow"}).json()
    assert any("AI model could not be used" in note for note in body["report"]["review_notes"])


def test_the_example_env_file_documents_the_switch():
    assert "SHERLOCK_AI_ENABLED=true" in (BACKEND / ".env.example").read_text()


# ---- Every library the app imports must be declared ---------------------------------------

# import name -> the name it is installed under
_DISTRIBUTIONS = {"pydantic_settings": "pydantic-settings"}


def _declared() -> set[str]:
    data = tomllib.loads((BACKEND / "pyproject.toml").read_text())
    names = set()
    for requirement in data["project"]["dependencies"]:
        name = requirement
        for separator in ("[", ">", "<", "=", "!", "~", " ", ";"):
            name = name.split(separator)[0]
        names.add(name.casefold().replace("_", "-"))
    return names


def _imported_third_party() -> set[str]:
    """Top-level modules the app really imports (parsed, so docstrings cannot fool it)."""
    found = set()
    for path in (BACKEND / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            else:
                continue
            for module in modules:
                top = module.split(".")[0]
                if top not in sys.stdlib_module_names and top not in {"app", "__future__"}:
                    found.add(top)
    return found


def test_every_third_party_library_the_app_imports_is_declared_in_pyproject():
    declared = _declared()
    missing = sorted(
        module for module in _imported_third_party()
        if _DISTRIBUTIONS.get(module, module).casefold().replace("_", "-") not in declared
    )
    assert missing == [], (
        f"imported but not declared in pyproject.toml: {missing}. "
        "It only works today if another library happens to install it."
    )


def test_httpx_is_a_runtime_dependency_not_a_dev_only_one():
    assert "httpx" in _declared()
