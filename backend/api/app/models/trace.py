from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import TraceStatus

# from app.core.exceptions import
from app.core.exceptions import (
    CircularParentError,
    DuplicateSpanError,
    MissingRootSpanError,
    MultipleRootSpansError,
    SelfParentError,
    TraceSpanMismatchError,
    UnknownParentError,
)
from app.models.span import TRACE_ID_PATTERN, Span, ensure_utc, validate_hex_id


class Trace(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    trace_id: str
    project_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    start_time: datetime | None = None
    end_time: datetime | None = None
    status: TraceStatus = TraceStatus.RUNNING
    spans: list[Span] = Field(default_factory=list)


    # ------------------------------------------------------------------
    # Field validation
    # ------------------------------------------------------------------

    @field_validator("trace_id")
    @classmethod
    def validate_trace_id(cls, value: str) -> str:
        return validate_hex_id(value, TRACE_ID_PATTERN, "trace_id")


    @field_validator("start_time", "end_time")
    @classmethod
    def validate_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        return ensure_utc(value)


    # ------------------------------------------------------------------
    # Model validation
    # ------------------------------------------------------------------

    @model_validator(mode="after")
    def validate_time_range(self) -> Trace:
        if(
            self.start_time is not None
            and self.end_time is not None
            and self.end_time < self.start_time
        ):
            raise ValueError("end_time cannot be before start_time")

        return self


    @model_validator(mode="after")
    def validate_span_relationship(self) -> Trace:
        self._validate_all(self.spans, strict=self.status is TraceStatus.COMPLETED)

        return self


    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_span(self, span: Span) -> None:

        self._validate_all(
            [*self.spans, span], strict=self.status is TraceStatus.COMPLETED
        )
        self.spans.append(span)


    def mark_complete(self) -> None:
        self._validate_all(self.spans, strict=True)
        self.status = TraceStatus.COMPLETED


    @property
    def root_spans(self) -> list[Span]:
        return[span for span in self.spans if span.parent_span_id is None]


    @property
    def duration_ms(self) -> float | None:

        if self.spans:
            first_start = min(span.start_time for span in self.spans)
            completed_ends = [
                span.end_time for span in self.spans if span.end_time is not None
            ]
            if completed_ends:
                return (max(completed_ends) - first_start).total_seconds() * 1000
        
        if self.start_time is not None and self.end_time is not None:
            return (self.end_time - self.start_time).total_seconds() * 1000
        return None

    
    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _validate_all(self, spans: Sequence[Span], *, strict: bool) -> None:
        for span in spans:
            if span.trace_id != self.trace_id:
                raise TraceSpanMismatchError(
                    f"Span {span.span_id} belongs to trace {span.trace_id}, "
                    f"not {self.trace_id}"
                )
        _validate_hierarchy(spans, strict=strict)
    
def _validate_hierarchy(spans: Sequence[Span], *, strict: bool) -> None:
    by_id: dict[str, Span] = {}

    for span in spans:
        if span.span_id in by_id:
            raise DuplicateSpanError(f"duplicate span_id {span.span_id} in trace")
        by_id[span.span_id] = span

    for span in spans:
        if span.parent_span_id == span.span_id:
            raise SelfParentError(f"Span {span.span_id} cannot be its own parent")

    cycle_origin = _find_cycle_origin(spans, by_id)
    
    if cycle_origin is not None:
        raise CircularParentError(
            f"circular parent relationship involving span {cycle_origin}"
        )

    if not strict:
        return

    for span in spans:
        if span.parent_span_id is not None and span.parent_span_id not in by_id:
            raise UnknownParentError(
                f"Span {span.span_id} references missing parent span "
                F"{span.parent_span_id}"
            )

    roots = [span for span in spans if span.parent_span_id is None]
    if len(roots) > 1:
        root_ids = ", ".join(span.span_id for span in roots)
        raise MultipleRootSpansError(
            f"trace must have exactly one root span, found {len(roots)}: {root_ids}"
        )

    if not roots:
        raise MissingRootSpanError(
            "trace mush have exaclty one root span, found none"
        )


def _find_cycle_origin(spans: Sequence[Span], by_id: dict[str, Span]) -> str | None:
    resolved: set[str] = set()

    for span in spans:
        if span.span_id in resolved:
            continue
        
        walking: set[str] = set()
        order: list[str] = []
        current: Span | None = span

        while current is not None and current.span_id not in resolved:
            if current.span_id in walking:
                return current.span_id
            walking.add(current.span_id)
            order.append(current.span_id)
            parent_id = current.parent_span_id
            current = by_id.get(parent_id) if parent_id is not None else None

        resolved.update(order)
    return None