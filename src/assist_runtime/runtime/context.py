"""Execution and prompt-context models with centralized token budgeting."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Iterable

from assist_runtime.config.settings import RuntimeSettings


@dataclass
class ExecutionContext:
    current_working_directory: Path = field(default_factory=Path.cwd)
    active_repo_path: Path | None = None
    active_file_path: Path | None = None


class ContextManager:
    """Select and bound context by responsibility instead of slicing history."""

    def __init__(self, budget_tokens: int | None = None, model: str | None = None) -> None:
        settings = RuntimeSettings.from_environment()
        window_budget = settings.model_context_window_tokens - settings.reserved_output_tokens
        self.budget_tokens = min(budget_tokens or settings.context_budget_tokens, window_budget)
        self.model = model or settings.llm_model

    def _node_budget(self, fraction: float, minimum: int) -> int:
        return min(self.budget_tokens, max(minimum, int(self.budget_tokens * fraction)))

    @staticmethod
    @lru_cache(maxsize=16)
    def _encoding_for(model: str | None):
        try:
            import tiktoken

            if model:
                try:
                    return tiktoken.encoding_for_model(model)
                except KeyError:
                    pass
            return tiktoken.get_encoding("cl100k_base")
        except ImportError:
            return None

    @staticmethod
    def count_tokens(text: str, model: str | None = None) -> int:
        """Use a model tokenizer when installed, with a safe portable estimate."""
        encoding = ContextManager._encoding_for(model)
        if encoding is not None:
            return len(encoding.encode(text))
        return max(1, (len(text) + 3) // 4) if text else 0

    @staticmethod
    def _compress(text: str, max_chars: int) -> str:
        """Select representative lines while retaining decisions, errors and references."""
        compact = text.strip()
        if len(compact) <= max_chars:
            return compact
        marker = "[detail omitted; retrieve the referenced artifact for full content]"
        budget = max(0, max_chars - len(marker) - 2)
        lines = compact.splitlines()
        if len(lines) <= 2:
            head = budget * 2 // 3
            tail = budget - head
            return f"{compact[:head]}\n{marker}\n{compact[-tail:] if tail else ''}"

        important = re.compile(
            r"(?i)(decision|completed|pending|error|failed|warning|artifact|reference|path|file|line|status|todo|must|cannot|constraint)"
        )
        selected: dict[int, str] = {0: lines[0], len(lines) - 1: lines[-1]}
        for index, line in enumerate(lines):
            if important.search(line):
                selected[index] = line
        ordered = sorted(selected.items())
        output: list[tuple[int, str]] = []
        used = 0
        for item in ordered:
            allowance = max(0, budget - used - (1 if output else 0))
            if allowance <= 0:
                break
            line = item[1]
            if len(line) > allowance:
                line = line[:allowance]
            output.append((item[0], line))
            used += len(line) + (1 if output else 0)
        if not output:
            return compact[:budget]
        rendered: list[str] = []
        prior = -1
        for index, line in output:
            if prior >= 0 and index > prior + 1 and len("\n".join(rendered)) + len(marker) < budget:
                rendered.append("[…]")
            rendered.append(line)
            prior = index
        return "\n".join(rendered)[:budget] + "\n" + marker

    def _select(self, sections: Iterable[tuple[str, str, int]], budget: int | None = None) -> str:
        chosen: list[str] = []
        remaining = budget or self.budget_tokens
        for title, content, priority in sorted(sections, key=lambda item: item[2]):
            if not content:
                continue
            rendered = f"## {title}\n{content.strip()}"
            tokens = self.count_tokens(rendered, self.model)
            if tokens <= remaining:
                chosen.append(rendered)
                remaining -= tokens
            elif priority <= 1 and remaining > 16:
                allowance = remaining * 4
                compact = self._compress(content, allowance)
                rendered = f"## {title}\n{compact}"
                # Check again after adding headings/markers; preserve the hard budget.
                while self.count_tokens(rendered, self.model) > remaining and allowance > 8:
                    allowance = max(8, allowance - max(8, allowance // 8))
                    rendered = f"## {title}\n{self._compress(content, allowance)}"
                if self.count_tokens(rendered, self.model) <= remaining:
                    chosen.append(rendered)
                    remaining -= self.count_tokens(rendered, self.model)
        return "\n\n".join(chosen)

    def for_planner(
        self, user_request: str, summary: str = "", recent_history: str = "",
        retrieved_memory: str = "", repository_context: str = "", pending: str = "",
    ) -> str:
        return self._select([
            ("Current user request", user_request, 0),
            ("Pending execution", pending, 0),
            ("Conversation summary", summary, 1),
            ("Relevant prior conversation", retrieved_memory, 1),
            ("Recent conversation", recent_history, 2),
            ("Repository evidence", repository_context, 2),
        ], budget=self._node_budget(0.65, 500))

    def for_agent(self, summary: str = "", recent_history: str = "", retrieved_memory: str = "") -> str:
        return self._select([
            # The newest messages are at the end, and matter most for follow-up requests.
            ("Recent conversation", recent_history[-self.budget_tokens * 2:], 0),
            ("Conversation summary", summary, 1),
            ("Relevant prior conversation", retrieved_memory, 1),
        ])

    def for_router(self, step: str, tool_schema: str, permission: str = "") -> str:
        return self._select([
            ("Current plan step", step, 0), ("Tool input schema", tool_schema, 0),
            ("Permission policy", permission, 0),
        ], budget=self._node_budget(0.25, 300))

    def for_executor(self, tool_name: str, arguments: str, workspace: str) -> str:
        return self._select([
            ("Tool", tool_name, 0), ("Validated arguments", arguments, 0),
            ("Workspace", workspace, 0),
        ], budget=self._node_budget(0.20, 300))

    def for_reflection(
        self, objective: str, step: str, result_summary: str, ledger: str,
        error: str = "", tool_input: str = "",
    ) -> str:
        return self._select([
            ("Objective", objective, 0), ("Completed step", step, 0),
            ("Current result", result_summary, 0), ("Execution ledger", ledger, 1),
            ("Error", error, 0), ("Tool input", tool_input, 1),
        ], budget=self._node_budget(0.35, 400))

    def for_responder(
        self, user_request: str, summary: str, recent_history: str,
        execution_summary: str, evidence: str = "",
    ) -> str:
        return self._select([
            ("Current user request", user_request, 0),
            ("Execution results", execution_summary, 0),
            ("Evidence and citations", evidence, 1),
            ("Conversation summary", summary, 1),
            ("Recent conversation", recent_history, 2),
        ], budget=self._node_budget(0.50, 500))

    def build_memory_update_prompt(self, old_summary: str, messages: str) -> str:
        return self._select([
            ("Existing summary", old_summary, 0),
            ("New conversation messages", messages, 0),
        ], budget=self._node_budget(0.30, 500))
