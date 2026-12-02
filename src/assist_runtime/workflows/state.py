from typing import Any
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from uuid import uuid4
from typing import Any, Literal

class WorkflowState(BaseModel):
    """Structured execution state for any workflow."""

    workflow_id: str = Field(default_factory=lambda: str(uuid4()))
    workflow_name: str = ""
    goal: str = ""

    # Step tracking
    current_step: str | None = None
    completed_steps: list[str] = Field(default_factory=list)
    pending_steps: list[str] = Field(default_factory=list)
    failed_steps: list[str] = Field(default_factory=list)

    # Data flow
    step_outputs: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[str] = Field(default_factory=list)

    # Metadata
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    status: Literal["pending", "running", "completed", "failed", "interrupted"] = "pending"
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
