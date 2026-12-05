# Listing Moderation Service

Prototype HTTP service for accepting classified listings and asynchronously deciding whether to publish, reject, or send them for human review.

## Run

Requirements: `make`, Docker, and Docker Compose. The application runtime and PostgreSQL run in containers.

```sh
make run                 # API at http://localhost:8080
PORT=8081 make run        # API at http://localhost:8081
```

`make run` starts PostgreSQL and the API in the foreground. Stop it with Ctrl+C; the Make target stops the Compose resources it started.

## Test

```sh
make test
```

Tests use Docker Compose to start the database and run pytest; no separately running service is needed. Test dependencies are removed when the target exits. Docker image access is needed on the first run.

## API

The normative contract is [`openapi.yaml`](openapi.yaml). Main operations:

- `POST /v1/listings` accepts a listing and requires an `Idempotency-Key` header.
- `GET /v1/listings/{id}` reads status and the current committed decision/reasons.
- `POST /v1/listings/{id}/decision` lets a moderator resolve `needs_human` listings.
- `GET /livez` and `GET /readyz` are process liveness and service readiness probes.

## Project instructions and AI use

Project-specific instructions for AI coding tools are in [`AGENTS.md`](AGENTS.md). The project was developed with Claude and Codex; see [`AI-NOTES.md`](AI-NOTES.md) for the working account. Assumptions and open brief interpretations are recorded in [`ASSUMPTIONS.md`](ASSUMPTIONS.md), and design/topology are in [`ARCHITECTURE.md`](ARCHITECTURE.md).
