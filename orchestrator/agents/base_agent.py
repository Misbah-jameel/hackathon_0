"""Base classes for the Platinum-tier multi-agent pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.vault_tools import VaultState


@dataclass
class AgentResult:
    """Result returned by every agent after one run."""

    agent_name: str
    status: str           # "completed" | "skipped" | "error"
    messages: list[str]
    elapsed_seconds: float
    tasks_processed: int = 0
    decisions_executed: int = 0


class BaseAgent(ABC):
    """Abstract base class for all pipeline agents."""

    def __init__(
        self,
        vault_path: Path,
        safety_rules: dict,
        mcp_registry,
    ) -> None:
        self.vault_path = vault_path
        self.safety_rules = safety_rules
        self.mcp_registry = mcp_registry

    @abstractmethod
    def run(self, state: VaultState) -> AgentResult:
        """Execute this agent against the given vault state."""
