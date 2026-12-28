from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from app.orchestrator.pipeline import WorkflowConfig


class WorkflowCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = ""
    niche: str = Field(default="", max_length=200)  # empty uses the saved channel profile
    source_idea_id: str = ""
    config: WorkflowConfig = Field(default_factory=WorkflowConfig)


class StageUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str = ""
    approval_phrase: str | None = None
    approved_by: str | None = None
    actor: str | None = None
    artifact_ref: str = ""
    notes: str = ""


class AgentDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    workflow_id: int | None = None
    input: dict[str, Any] = Field(default_factory=dict)


class MemoryWriteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    category: str = "general"
    key: str = ""
    value: str = ""
    source: str = "owner"
    confidence: float = 1.0
