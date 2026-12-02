"""
Tool router node — validates and routes the current plan step
to the tool executor.

The planner is responsible for generating:
- tool_suggested
- tool_input

This node ONLY:
- validates tool existence
- extracts tool payload
- routes execution
"""

from __future__ import annotations

import logging
from pydantic import ValidationError
from typing import Any

from langchain_core.messages import AIMessage

from assist_runtime.graph.state import GraphState
from assist_runtime.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def create_tool_router_node(
    tool_registry: ToolRegistry,
) -> Any:

    async def tool_router_node(
        state: GraphState
    ) -> dict[str, Any]:

        try:

            plan = state.get("current_plan")

            step_index = state.get(
                "current_step_index",
                0
            )

            if plan is None:

                return {
                    "error": "No execution plan found.",
                    "next_node": "error_handler",
                    "messages": [
                        AIMessage(
                            content="[TOOL_ROUTER ERROR] Missing execution plan."
                        )
                    ]
                }

            if not 0 <= step_index < len(plan.steps):

                return {
                    "error": (
                        f"Step index {step_index} "
                        f"out of range."
                    ),
                    "next_node": "error_handler",
                    "messages": [
                        AIMessage(
                            content=(
                                f"[TOOL_ROUTER ERROR] "
                                f"Invalid step index: {step_index}"
                            )
                        )
                    ]
                }

            current_iteration = state.get("current_iteration", 0)
            max_iterations = state.get("max_iterations", 10)
            if current_iteration >= max_iterations:
                return {
                    "error": f"Maximum iteration limit reached ({current_iteration}/{max_iterations}).",
                    "next_node": "error_handler",
                    "messages": [AIMessage(content="[TOOL_ROUTER] Tool iteration limit reached.")],
                }

            current_step = plan.steps[step_index]

            if current_step.status != "pending":
                return {
                    "error": f"Step {step_index} is not pending (status={current_step.status}).",
                    "next_node": "error_handler",
                    "messages": [AIMessage(content=f"[TOOL_ROUTER ERROR] Step {step_index} cannot be executed twice.")],
                }

            tool_name = current_step.tool_suggested

            tool_input = current_step.tool_input or {}

            if not tool_name:

                return {
                    "error": (
                        f"Step {step_index} "
                        f"does not specify a tool."
                    ),
                    "next_node": "error_handler",
                    "messages": [
                        AIMessage(
                            content=(
                                f"[TOOL_ROUTER ERROR] "
                                f"No tool specified for step {step_index}"
                            )
                        )
                    ]
                }

            tool = tool_registry.get_tool(
                tool_name
            )

            if tool is None:

                return {
                    "error": (
                        f"Tool '{tool_name}' "
                        f"is not registered."
                    ),
                    "next_node": "error_handler",
                    "messages": [
                        AIMessage(
                            content=(
                                f"[TOOL_ROUTER ERROR] "
                                f"Tool '{tool_name}' not found."
                            )
                        )
                    ]
                }

            input_model = getattr(tool, "input_model", None)
            if input_model is not None:
                validated = input_model.model_validate(tool_input)
                tool_input = validated.model_dump(exclude_none=True)

            # Avoid mutating the input checkpoint object before returning an
            # explicit state update.
            updated_plan = plan.model_copy(deep=True)
            updated_plan.steps[step_index].status = "running"

            logger.info(
                "Routing tool '%s' with input keys: %s",
                tool_name,
                sorted(tool_input.keys()) if isinstance(tool_input, dict) else [],
            )

            return {

                "selected_tool": tool_name,

                "tool_input": tool_input,

                "current_plan": updated_plan,

                "next_node": "tool_executor",

                "error": None,

                "messages": [
                    AIMessage(
                        content=(
                            f"[TOOL_ROUTER] "
                            f"Executing '{tool_name}' "
                            f"for step {step_index}"
                        )
                    )
                ]
            }

        except (ValidationError, ValueError, TypeError) as exc:
            if isinstance(exc, ValidationError):
                details = exc.errors(include_input=False, include_url=False)
            else:
                details = [{"message": str(exc)}]
            safe_details = str(details)[:1000]
            logger.warning("Tool input validation failed")
            return {
                "error": f"Tool input validation failed: {safe_details}",
                "next_node": "error_handler",
                "messages": [AIMessage(content=f"[TOOL_ROUTER ERROR] Invalid tool input: {safe_details}")],
            }

        except Exception as exc:

            logger.exception(
                "Tool router node failed"
            )

            return {
                "error": f"Tool router failed: {exc}",
                "next_node": "error_handler",
                "messages": [
                    AIMessage(
                        content=(
                            f"[TOOL_ROUTER ERROR] {exc}"
                        )
                    )
                ]
            }

    return tool_router_node
