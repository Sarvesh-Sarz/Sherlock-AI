"""The suite must never reach services on the developer's machine or the internet.

A running Ollama would turn every API test into a model call (a small model
can take over a minute), and the network tool would send real requests. These
fail if the guards in conftest.py are ever removed, which no behavioural test
could detect on a machine where those services happen to be offline.
"""

import httpx
import pytest

from app.reasoning import ollama_reasoner
from app.tools import network


def test_tests_cannot_reach_a_real_ollama():
    with pytest.raises(httpx.ConnectError, match="disabled in tests"):
        ollama_reasoner.httpx.post("http://localhost:11434/api/chat")


def test_tests_cannot_reach_the_real_internet_through_the_network_tool():
    with pytest.raises(OSError, match="disabled in tests"):
        network._measure_once("www.msftconnecttest.com", 80, "/connecttest.txt", "x", 1.0)


def test_the_suite_ignores_a_developers_env_file(tmp_path, monkeypatch):
    """A real .env must not change test results: a Tavily key, AI off and a different
    Ollama address are exactly what made the suite pass on one machine and fail on another."""
    from app.core.config import Settings

    (tmp_path / ".env").write_text(
        "SHERLOCK_TAVILY_API_KEY=tvly-real-key\n"
        "SHERLOCK_AI_ENABLED=false\n"
        "SHERLOCK_OLLAMA_BASE_URL=http://localhost:11434\n"
        "SHERLOCK_OLLAMA_MODEL=some-other-model\n"
    )
    monkeypatch.chdir(tmp_path)  # Settings looks for .env in the working directory

    settings = Settings()
    assert settings.tavily_api_key is None
    assert settings.ai_enabled is True
    assert settings.ollama_base_url == "http://127.0.0.1:11434"
    assert settings.ollama_model != "some-other-model"


def test_shell_environment_variables_from_a_developer_do_not_leak_in():
    import os

    leaked = [name for name in os.environ if name.startswith("SHERLOCK_") and name != "SHERLOCK_DATABASE_PATH"]
    assert leaked == []
