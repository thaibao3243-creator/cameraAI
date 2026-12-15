from enum import Enum
from pydantic import BaseModel, Field
from typing import List, Optional


class ThreatLevel(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class VLMAnalysisOutput(BaseModel):
    has_human: bool
    object_types: List[str]
    trajectory: str
    action_description: str
    threat_level: ThreatLevel
    is_false_alarm: bool
    false_alarm_reason: Optional[str] = None
    confidence: float = Field(..., ge=0, le=1)


class AnalyzeGridResponse(VLMAnalysisOutput):
    event_id: Optional[str] = None
    provider_used: Optional[str] = None
    latency_ms: Optional[int] = None
    grid_image_url: Optional[str] = None
    webhook_dispatched: bool = False
    cooldown_suppressed: bool = False
