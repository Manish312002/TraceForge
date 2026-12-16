from datetime import UTC, datetime, timedelta, timezone

import pytest
from app.core.enums import SpanKind, SpanStatus
from app.models.span import Span, SpanEvent
from pydantic import ValidationError

TRACE_ID = "0123456789abcdef0123456789abcdef"
SPAN_ID = "0123456789abcdef"
PARENT_SPAN_ID = "ffffffffffffffff"
utc = UTC
START = datetime(2026, 12, 12, 10, 0, 0, tzinfo=utc)


def make_span(**overrides) -> Span:
    """Build a valid span, letting tests override any field."""
    payload = {
        "trace_id": TRACE_ID,
        "span_id": SPAN_ID,
        "name": "generate-answer",
        "start_time": START,
    }
    payload.update(overrides)
    return Span(**payload)


class TestSpanDefaults:
    def test_valid_span_is_created_with_defaults(self):
        span = make_span()

        assert span.trace_id == TRACE_ID
        assert span.span_id == SPAN_ID
        assert span.parent_span_id is None
        assert span.kind is SpanKind.INTERNAL
        assert span.status is SpanStatus.UNSET
        assert span.attributes == {}
        assert span.events == []

    def test_kind_and_status_can_be_set(self):
        span = make_span(kind=SpanKind.SERVER, status=SpanStatus.ERROR)

        assert span.kind is SpanKind.SERVER
        assert span.status is SpanStatus.ERROR

    def test_kind_accepts_string_value(self):
        assert make_span(kind="CLIENT").kind is SpanKind.CLIENT


class TestSpanIdentifiers:
    def test_hex_identifiers_are_normalised_to_lowercase(self):
        span = make_span(trace_id=TRACE_ID.upper(), span_id=SPAN_ID.upper())

        assert span.trace_id == TRACE_ID
        assert span.span_id == SPAN_ID

    @pytest.mark.parametrize(
        "bad_trace_id",
        ["", "abc", "z" * 32, "0" * 31, "0" * 33, "0" * 32 + "!"],
    )
    def test_invalid_trace_id_is_rejected(self, bad_trace_id):
        with pytest.raises(ValidationError, match="trace_id"):
            make_span(trace_id=bad_trace_id)

    @pytest.mark.parametrize(
        "bad_span_id",
        ["", "abc", "g" * 16, "0" * 15, "0" * 17],
    )
    def test_invalid_span_id_is_rejected(self, bad_span_id):
        with pytest.raises(ValidationError, match="span_id"):
            make_span(span_id=bad_span_id)

    def test_parent_span_id_is_optional(self):
        assert make_span(parent_span_id=None).parent_span_id is None

        span = make_span(parent_span_id=PARENT_SPAN_ID)
        assert span.parent_span_id == PARENT_SPAN_ID

    def test_invalid_parent_span_id_is_rejected(self):
        with pytest.raises(ValidationError, match="parent_span_id"):
            make_span(parent_span_id="1234")  # too short


class TestSpanTimestamps:
    def test_naive_start_time_is_rejected(self):
        with pytest.raises(ValidationError, match="timezone-aware"):
            make_span(start_time=datetime(2026, 12, 12, 10, 0, 0))

    def test_naive_end_time_is_rejected(self):
        with pytest.raises(ValidationError, match="timezone-aware"):
            make_span(end_time=datetime(2026, 12, 12, 10, 0, 1))

    def test_timestamps_are_normalised_to_utc(self):
        plus8 = timezone(timedelta(hours=8))
        span = make_span(
            start_time=datetime(2026, 12, 12, 18, 0, 0, tzinfo=plus8),
            end_time=datetime(2026, 12, 12, 18, 0, 0, 500000, tzinfo=plus8),
        )

        assert span.start_time == START
        assert span.end_time == START + timedelta(milliseconds=500)

    def test_end_time_before_start_time_is_rejected(self):
        with pytest.raises(
            ValidationError, match="end_time cannot be before start_time"
        ):
            make_span(end_time=START - timedelta(milliseconds=1))

    def test_zero_duration_is_allowed(self):
        assert make_span(end_time=START).duration_ms == 0.0


class TestSpanDuration:
    def test_duration_is_reported_in_milliseconds(self):
        span = make_span(end_time=START + timedelta(milliseconds=800))

        assert span.duration_ms == 800.0

    def test_open_span_has_no_duration(self):
        assert make_span().duration_ms is None


class TestSpanAttributesAndEvents:
    def test_attributes_are_stored(self):
        span = make_span(attributes={"operation.type": "llm", "tokens": 128})

        assert span.attributes == {"operation.type": "llm", "tokens": 128}

    def test_events_are_stored(self):
        event = SpanEvent(
            name="retry",
            timestamp=START + timedelta(milliseconds=10),
            attributes={"attempt": 2},
        )
        span = make_span(events=[event])

        assert span.events[0] == event

    def test_event_requires_a_name(self):
        with pytest.raises(ValidationError):
            SpanEvent(name="", timestamp=START)

    def test_event_requires_timezone_aware_timestamp(self):
        with pytest.raises(ValidationError, match="timezone-aware"):
            SpanEvent(name="retry", timestamp=datetime(2026, 12, 12, 10, 0, 0))