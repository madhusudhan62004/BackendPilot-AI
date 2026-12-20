from datetime import datetime

from pydantic import BaseModel, Field


class AnalysisStatusResponse(BaseModel):
    repository_id: str
    status: str
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    model_version: int | None = None
    message: str | None = None


class AnalysisSummaryResponse(BaseModel):
    repository_id: str
    repository_name: str
    model_version: int
    schema_version: str
    analyzed_at: datetime
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    file_count: int
    node_count: int
    relationship_count: int
    node_counts: dict[str, int] = Field(default_factory=dict)
    relationship_counts: dict[str, int] = Field(default_factory=dict)