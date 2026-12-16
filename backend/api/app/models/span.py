import re
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import SpanKind, SpanStatus

TRACE_ID_PATTERN = re.compile(r"^[0-9a-fA-F]{32}$")
SPAN_ID_PATTERN = re.compile(r"^[0-9a-fA-F]{16}$")

_HEX_ID_LENGTH = {
    TRACE_ID_PATTERN: 32,
    SPAN_ID_PATTERN: 16,
}


def validate_hex_id(value: str, pattern: re.Pattern[str], name: str) -> str:
    if not pattern.fullmatch(value):
        raise ValueError(f"Invalid {name} format")

    if set(value) == {"0"}:
        raise ValueError(f"{name} cannot be all zeros")

    return value.lower()


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware")      

    return value.astimezone(UTC)

class SpanEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    timestamp: datetime
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Event name cannot be empty")
        return value

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        return ensure_utc(value)

class Span(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    name: str
    kind: SpanKind = SpanKind.INTERNAL
    start_time: datetime
    end_time: datetime | None = None
    status: SpanStatus = SpanStatus.UNSET
    attributes: dict[str, Any] = Field(default_factory=dict)
    events: list[SpanEvent] = Field(default_factory=list)


    @field_validator("trace_id")
    @classmethod
    def valid_trace_id(cls, value:str) -> str:
        return validate_hex_id(
            value, TRACE_ID_PATTERN, "trace_id"
        )


    @field_validator("span_id", "parent_span_id")
    @classmethod
    def validate_span_ids(cls, value: str | None):
        if value is None:
            return None

        return validate_hex_id(
            value, SPAN_ID_PATTERN, "span_id"
        )

    
    @field_validator("start_time", "end_time")
    @classmethod
    def validate_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        
        return ensure_utc(value)

        
        
    
    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end_time and self.end_time < self.start_time:
            raise ValueError("end_time cannot be before start_time")

        return self

    
    @property
    def duration_ms(self) -> float|None:
        if self.end_time is None:
            return None

        return(self.end_time - self.start_time).total_seconds() * 1000

