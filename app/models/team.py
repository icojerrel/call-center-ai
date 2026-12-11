from datetime import UTC, datetime

from pydantic import BaseModel, Field


class HandoffRecordModel(BaseModel):
    """Audittrail van agent-naar-agent overdracht binnen één gesprek."""

    from_agent_id: str | None = None
    to_agent_id: str
    reason: str
    summary: str
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))