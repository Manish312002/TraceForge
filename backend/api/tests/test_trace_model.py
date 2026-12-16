"""Tests for the Trace domain model (Tasks C and D)."""

from datetime import UTC, datetime, timedelta

import pytest
from app.core.enums import SpanKind, TraceStatus
from app.core.exceptions import (
    CircularParentError,
    DuplicateSpanError,
    MissingRootSpanError,
    MultipleRootSpansError,
    SelfParentError,
    TraceSpanMismatchError,
    UnknownParentError,
)
from app.models.span import Span
from app.models.trace import Trace
from pydantic import ValidationError

TRACE_ID = "0123456789abcdef0123456789abcdef"
OTHER_TRACE_ID = "fedcba9876543210fedcba9876543210"
utc = UTC
BASE = datetime(2026, 12, 12, 10, 0, 0, tzinfo=utc)

SPAN_IDS = {
    "classify-query": "1111111111111111",
    "search-knowledge": "2222222222222222",
    "database-query": "3333333333333333",
    "generate-answer": "4444444444444444",
    "second-root": "5555555555555555",
    "late-child": "6666666666666666",
}


def make_span(
    name: str,
    *,
    parent: str | None = None,
    start_ms: int = 0,
    end_ms: int | None = None,
    trace_id: str = TRACE_ID,
    **overrides,
) -> Span:
    payload = {
        "trace_id": trace_id,
        "span_id": SPAN_IDS[name],
        "name": name,
        "start_time": BASE + timedelta(milliseconds=start_ms),
    }
    if parent is not None:
        payload["parent_span_id"] = SPAN_IDS[parent]
    if end_ms is not None:
        payload["end_time"] = BASE + timedelta(milliseconds=end_ms)
    payload.update(overrides)
    return Span(**payload)


def example_spans() -> list[Span]:
    """The 'customer-query' execution from the Day 2 brief.

    classify-query (LLM, 300 ms) is the root; search-knowledge (tool,
    500 ms) is its child; database-query (DB, 200 ms) is a child of the
    search; generate-answer (LLM, 800 ms) starts after a short idle gap
    and closes the execution at 1.8 s.
    """
    return [
        make_span(
            "classify-query", start_ms=0, end_ms=300, kind=SpanKind.CLIENT
        ),
        make_span(
            "search-knowledge",
            parent="classify-query",
            start_ms=300,
            end_ms=800,
            kind=SpanKind.INTERNAL,
        ),
        make_span(
            "database-query",
            parent="search-knowledge",
            start_ms=500,
            end_ms=700,
            kind=SpanKind.CLIENT,
        ),
        make_span(
            "generate-answer",
            parent="classify-query",
            start_ms=1000,
            end_ms=1800,
            kind=SpanKind.CLIENT,
        ),
    ]


def make_trace(**overrides) -> Trace:
    payload = {
        "trace_id": TRACE_ID,
        "project_id": "proj_traceforge",
        "name": "customer-query",
    }
    payload.update(overrides)
    return Trace(**payload)


class TestTraceBasics:
    def test_defaults_to_running_without_spans(self):
        trace = make_trace()

        assert trace.status is TraceStatus.RUNNING
        assert trace.spans == []
        assert trace.duration_ms is None

    def test_invalid_trace_id_is_rejected(self):
        with pytest.raises(ValidationError, match="trace_id"):
            make_trace(trace_id="0" * 31)

    def test_project_and_name_are_required(self):
        with pytest.raises(ValidationError):
            Trace(trace_id=TRACE_ID, project_id="", name="customer-query")
        with pytest.raises(ValidationError):
            Trace(trace_id=TRACE_ID, project_id="proj_traceforge", name="")

    def test_naive_trace_timestamps_are_rejected(self):
        with pytest.raises(ValidationError, match="timezone-aware"):
            make_trace(start_time=datetime(2026, 12, 12, 10, 0, 0))

    def test_trace_end_before_start_is_rejected(self):
        with pytest.raises(
            ValidationError, match="end_time cannot be before start_time"
        ):
            make_trace(start_time=BASE, end_time=BASE - timedelta(seconds=1))


class TestSpanMembership:
    def test_span_from_another_trace_is_rejected(self):
        foreign = make_span("classify-query", trace_id=OTHER_TRACE_ID)

        with pytest.raises(ValidationError, match="belongs to trace"):
            make_trace(spans=[foreign])

    def test_add_span_rejects_foreign_spans(self):
        trace = make_trace()

        with pytest.raises(TraceSpanMismatchError):
            trace.add_span(make_span("classify-query", trace_id=OTHER_TRACE_ID))


class TestHierarchyInvariants:
    def test_duplicate_span_ids_are_rejected(self):
        spans = [make_span("classify-query"), make_span("classify-query")]

        with pytest.raises(ValidationError, match="duplicate span_id"):
            make_trace(spans=spans)

    def test_add_span_rejects_duplicate_span_ids(self):
        trace = make_trace()
        trace.add_span(make_span("classify-query"))

        with pytest.raises(DuplicateSpanError):
            trace.add_span(make_span("classify-query"))

    def test_span_cannot_be_its_own_parent(self):
        with pytest.raises(ValidationError, match="own parent"):
            make_trace(spans=[make_span("classify-query", parent="classify-query")])

    def test_add_span_rejects_self_parenting(self):
        trace = make_trace()

        with pytest.raises(SelfParentError):
            trace.add_span(make_span("classify-query", parent="classify-query"))

    def test_two_span_cycle_is_rejected(self):
        spans = [
            make_span("classify-query", parent="search-knowledge"),
            make_span("search-knowledge", parent="classify-query"),
        ]

        with pytest.raises(ValidationError, match="circular"):
            make_trace(spans=spans)

    def test_three_span_cycle_is_rejected(self):
        spans = [
            make_span("classify-query", parent="search-knowledge"),
            make_span("search-knowledge", parent="database-query"),
            make_span("database-query", parent="classify-query"),
        ]

        with pytest.raises(ValidationError, match="circular"):
            make_trace(spans=spans)

    def test_add_span_rejects_cycles(self):
        trace = make_trace()
        trace.add_span(make_span("classify-query", parent="search-knowledge"))

        with pytest.raises(CircularParentError):
            trace.add_span(make_span("search-knowledge", parent="classify-query"))


class TestRunningTraceLeniency:
    def test_missing_parents_are_tolerated_while_running(self):
        # A child span frequently arrives before its parent.
        trace = make_trace(spans=[make_span("search-knowledge", parent="classify-query")])

        assert len(trace.spans) == 1

    def test_multiple_roots_are_tolerated_while_running(self):
        spans = [make_span("classify-query", end_ms=300), make_span("second-root")]
        trace = make_trace(spans=spans)

        assert len(trace.root_spans) == 2

    def test_failed_trace_stays_lenient_about_missing_parents(self):
        # A crashed execution may never have flushed the parent span.
        spans = [make_span("search-knowledge", parent="classify-query")]
        trace = make_trace(spans=spans, status="FAILED")

        assert trace.status is TraceStatus.FAILED

    def test_spans_can_be_added_out_of_order(self):
        trace = make_trace()
        trace.add_span(
            make_span(
                "database-query", parent="search-knowledge", start_ms=500, end_ms=700
            )
        )
        trace.add_span(make_span("classify-query", start_ms=0, end_ms=300))
        trace.add_span(
            make_span(
                "search-knowledge", parent="classify-query", start_ms=300, end_ms=800
            )
        )
        trace.add_span(
            make_span(
                "generate-answer", parent="classify-query", start_ms=1000, end_ms=1800
            )
        )
        trace.mark_complete()

        assert trace.duration_ms == 1800.0


class TestCompletedTraceStrictness:
    def test_missing_parents_are_rejected_once_completed(self):
        spans = [make_span("search-knowledge", parent="classify-query")]

        with pytest.raises(ValidationError, match="references missing parent"):
            make_trace(spans=spans, status=TraceStatus.COMPLETED)

    def test_multiple_roots_are_rejected_once_completed(self):
        spans = [make_span("classify-query"), make_span("second-root")]

        with pytest.raises(ValidationError, match="exactly one root span"):
            make_trace(spans=spans, status=TraceStatus.COMPLETED)

    def test_completed_trace_requires_a_root(self):
        with pytest.raises(ValidationError, match="root span"):
            make_trace(status=TraceStatus.COMPLETED)

    def test_mark_complete_enforces_strict_hierarchy(self):
        trace = make_trace(
            spans=[make_span("search-knowledge", parent="classify-query")]
        )

        with pytest.raises(UnknownParentError):
            trace.mark_complete()
        assert trace.status is TraceStatus.RUNNING  # failure leaves it open

        trace.add_span(make_span("classify-query"))
        trace.mark_complete()
        assert trace.status is TraceStatus.COMPLETED

    def test_mark_complete_on_empty_trace_is_rejected(self):
        with pytest.raises(MissingRootSpanError):
            make_trace().mark_complete()

    def test_extending_a_completed_trace_keeps_it_valid(self):
        trace = make_trace(spans=[make_span("classify-query", end_ms=300)])
        trace.mark_complete()

        with pytest.raises(MultipleRootSpansError):
            trace.add_span(make_span("second-root"))

        trace.add_span(make_span("generate-answer", parent="classify-query"))
        assert len(trace.spans) == 2


class TestTraceDuration:
    def test_duration_spans_earliest_start_to_latest_end(self):
        trace = make_trace(spans=example_spans())

        assert trace.duration_ms == 1800.0

    def test_open_spans_do_not_count_towards_duration(self):
        spans = [
            make_span("classify-query", start_ms=0, end_ms=300),
            make_span("search-knowledge", parent="classify-query", start_ms=300),
        ]

        assert make_trace(spans=spans).duration_ms == 300.0

    def test_duration_falls_back_to_trace_level_timestamps(self):
        trace = make_trace(
            start_time=BASE,
            end_time=BASE + timedelta(milliseconds=1800),
        )

        assert trace.duration_ms == 1800.0

    def test_duration_is_none_without_information(self):
        assert make_trace().duration_ms is None


class TestExampleExecution:
    def test_customer_query_example_from_the_brief(self):
        trace = make_trace(spans=example_spans())
        trace.mark_complete()

        assert trace.status is TraceStatus.COMPLETED
        assert trace.duration_ms == 1800.0
        assert [span.name for span in trace.root_spans] == ["classify-query"]

        by_name = {span.name: span for span in trace.spans}
        assert by_name["classify-query"].duration_ms == 300.0
        assert by_name["search-knowledge"].duration_ms == 500.0
        assert by_name["database-query"].duration_ms == 200.0
        assert by_name["generate-answer"].duration_ms == 800.0
        # The database query is a child of the search operation.
        assert (
            by_name["database-query"].parent_span_id
            == by_name["search-knowledge"].span_id
        )