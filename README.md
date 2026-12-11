
# TraceForge

Open-source observability and evaluation
platform for AI applications and agents.

## Vision

TraceForge helps developers understand,
debug, evaluate and optimize AI applications
through structured execution traces,
performance analytics and evaluation tools.

## Current Status

Early development - v0.1.0

## Technology Stack

- Python
- FastAPI
- PostgreSQL
- OpenTelemetry
- React
- TypeScript

## Local Development

Install dependencies:

    uv sync

Run API:

    uv run uvicorn app.main:app --reload --app-dir backend/api

Run tests:

    uv run pytest backend/api/tests -v

## License

Apache License 2.0
