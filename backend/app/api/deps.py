"""Dependency wiring for the API layer.

FastAPI's `Depends` calls these functions to build request handlers'
arguments. Keeping the wiring here — rather than instantiating services
inside endpoint functions — means endpoints stay easy to test and the
swap from in-memory storage to a real database touches only
`get_investigation_repository`.
"""

from functools import lru_cache

from app.core.config import get_settings
from app.planner.planner import Planner
from app.reasoning.baseline_reasoner import BaselineReasoner
from app.reasoning.hybrid_reasoner import HybridReasoner
from app.reasoning.ollama_reasoner import OllamaReasoner
from app.reasoning.reasoner import Reasoner
from app.research.researcher import UnconfiguredResearcher
from app.research.tavily_researcher import TavilyResearcher
from app.repositories.investigation_repository import InvestigationRepository
from app.repositories.sqlite_investigation_repository import (
    SqliteInvestigationRepository,
)
from app.services.investigation_service import InvestigationService
from app.tools.tool_manager import ToolManager


@lru_cache
def get_investigation_repository() -> InvestigationRepository:
    """Return the process-wide investigation repository.

    Cases are stored in SQLite at `Settings.database_path` so they
    survive restarts. Cached so every request shares one connection.
    Callers only depend on the `InvestigationRepository` interface.
    """
    return SqliteInvestigationRepository(get_settings().database_path)


@lru_cache
def get_planner() -> Planner:
    """Return the process-wide Planner.

    Cached since `Planner` is stateless (its rules are module-level data
    in `app.planner.rules`) — a fresh instance per request would behave
    identically, this just avoids the pointless reallocation.
    """
    return Planner()


@lru_cache
def get_tool_manager() -> ToolManager:
    """Return the process-wide ToolManager.

    Cached since `ToolManager` is stateless — its registry is fixed at
    class-definition time — so one shared instance behaves identically
    to a fresh one per request.
    """
    return ToolManager()


@lru_cache
def get_researcher():
    """Return the configured research backend.

    Uses Tavily when an API key is configured. Otherwise Sherlock
    gracefully falls back to an unconfigured researcher.
    """
    settings = get_settings()

    if settings.tavily_api_key:
        return TavilyResearcher(
            api_key=settings.tavily_api_key
        )

    return UnconfiguredResearcher()

@lru_cache
def get_reasoner() -> Reasoner:
    """Return the process-wide Reasoner.

    The deterministic `BaselineReasoner` always runs and is never
    overridden; a local Ollama model can only add conclusions that survive
    an evidence check (see `HybridReasoner`, `OllamaReasoner`,
    `app.reasoning.grounding`). If Ollama isn't reachable, the configured
    model isn't pulled, or its response doesn't parse, the rule-based
    report is returned on its own, so Sherlock works with zero LLM
    configured and gets richer reasoning automatically the moment a local
    model is available; nothing needs to be enabled explicitly.
    Swapping in a different local backend (AMD-optimized inference,
    another runtime) means changing this one function, not
    `InvestigationService` or anything that calls it.
    """
    settings = get_settings()
    if not settings.ai_enabled:
        return BaselineReasoner()

    ollama_reasoner = OllamaReasoner(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )
    return HybridReasoner(rules=BaselineReasoner(), ai=ollama_reasoner)


def get_investigation_service() -> InvestigationService:
    """Build an InvestigationService for the current request."""
    return InvestigationService(
        repository=get_investigation_repository(),
        planner=get_planner(),
        tool_manager=get_tool_manager(),
        reasoner=get_reasoner(),
        researcher=get_researcher(),
    )
