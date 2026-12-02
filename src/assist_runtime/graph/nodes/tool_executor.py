"""
Tool executor node — actually runs the selected tool.

Delegates execution to the existing ``ToolExecutor`` infrastructure which
wraps the ``ToolRegistry``.  Captures the output (or exception) and
updates the plan step status accordingly.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

from langchain_core.messages import AIMessage
from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt

from assist_runtime.graph.state import GraphState
from assist_runtime.tools.executor import ToolExecutor
from assist_runtime.runtime.cache import RuntimeCache
from assist_runtime.config.settings import RuntimeSettings

logger = logging.getLogger(__name__)


def create_tool_executor_node(
    tool_executor: ToolExecutor,
) -> Any:
    """
    Factory that returns the tool-executor node function.

    Parameters
    ----------
    tool_executor:
        The existing ``ToolExecutor`` instance that wraps ``ToolRegistry``.
    """

    async def tool_executor_node(state: GraphState) -> dict[str, Any]:
        """
        Run ``tool_executor.execute(selected_tool, tool_input)`` and store
        the result in state.
        """
        tool_name = state.get("selected_tool")
        tool_input = state.get("tool_input") or {}

        if not tool_name:
            return {
                "error": "Tool executor called but no tool selected.",
                "next_node": "error_handler",
                "current_iteration": state.get("current_iteration", 0) + 1,
                "messages": [
                    AIMessage(content="[TOOL_EXECUTOR ERROR] No tool selected."),
                ],
            }

        try:
            logger.info(
                "Executing tool '%s' with input keys: %s",
                tool_name,
                sorted(tool_input.keys()) if isinstance(tool_input, dict) else [],
            )

            # Sensitive actions pause at a checkpoint. Resume supplies a bool;
            # an absent or negative decision never reaches the tool.
            approved = False
            if tool_executor.approval_required(tool_name, tool_input):
                approved = bool(interrupt({
                    "kind": "tool_approval",
                    "tool": tool_name,
                    "input": tool_input,
                    "workspace": str(tool_executor.workspace),
                }))
                if not approved:
                    return {
                        "error": f"Approval denied for tool '{tool_name}'",
                        "next_node": "error_handler",
                        "current_iteration": state.get("current_iteration", 0) + 1,
                        "messages": [AIMessage(content=f"[TOOL_EXECUTOR] Approval denied for '{tool_name}'.")],
                    }

            # ---- Run the tool asynchronously and safely ----
            result = await tool_executor.aexecute(tool_name, tool_input, approved=approved)

            # ---- Update plan step status ----
            plan = state.get("current_plan")
            step_index = state.get("current_step_index", 0)
            updated_plan = plan.model_copy(deep=True) if plan is not None else None
            if updated_plan and 0 <= step_index < len(updated_plan.steps):
                updated_plan.steps[step_index].status = "completed" if result.get("success") else "failed"

            # Format result for message
            if isinstance(result, (dict, list)):
                result_str = json.dumps(result, indent=2, default=str)
            else:
                result_str = str(result)

            output_ref = RuntimeCache.save_json(result, prefix="tool_result")
            output_limit = RuntimeSettings.from_environment().max_tool_output_chars
            preview = result_str[: min(1600, output_limit)]
            if len(result_str) > len(preview):
                preview += "\n[Output stored in artifact; retrieve by reference if needed.]"
            success = bool(result.get("success"))
            logger.info(
                "Tool '%s' completed (success=%s, %d chars output)",
                tool_name,
                success,
                len(result_str),
            )

            ledger = list(state.get("execution_ledger", []))
            ledger.append({
                "step_index": step_index,
                "tool": tool_name,
                "status": "completed" if success else "failed",
                "result_ref": output_ref,
                "summary": preview[:500],
            })

            return {
                "tool_output": {
                    "success": success,
                    "summary": preview[:1600],
                    "artifact_ref": output_ref,
                },
                "tool_output_ref": output_ref,
                "current_plan": updated_plan,
                "execution_ledger": ledger,
                "current_iteration": state.get("current_iteration", 0) + 1,
                "error": None if success else str(result.get("error", "Tool returned failure")),
                "messages": [
                    AIMessage(
                        content=(
                            f"[TOOL_EXECUTOR] Tool '{tool_name}' {'completed' if success else 'failed'}. "
                            f"Result reference: {output_ref}"
                        )
                    ),
                ],
            }

        except GraphInterrupt:
            # LangGraph interrupts are control-flow signals. Swallowing them
            # would turn an approval pause into an apparent tool failure.
            raise
        except Exception as exc:
            logger.exception("Tool '%s' execution failed", tool_name)

            # Mark step as failed
            plan = state.get("current_plan")
            step_index = state.get("current_step_index", 0)
            updated_plan = plan.model_copy(deep=True) if plan is not None else None
            if updated_plan and 0 <= step_index < len(updated_plan.steps):
                updated_plan.steps[step_index].status = "failed"

            ledger = list(state.get("execution_ledger", []))
            ledger.append({"step_index": step_index, "tool": tool_name, "status": "failed", "error": str(exc)})
            return {
                "error": f"Tool '{tool_name}' crashed: {exc}",
                "tool_output": None,
                "current_iteration": state.get("current_iteration", 0) + 1,
                "current_plan": updated_plan,
                "execution_ledger": ledger,
                "messages": [
                    AIMessage(
                        content=f"[TOOL_EXECUTOR ERROR] Tool '{tool_name}' failed: {exc}"
                    ),
                ],
            }

    return tool_executor_node
