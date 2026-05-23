# Event Ledger API

A FastAPI-based event ledger that handles financial transaction events with idempotency and out-of-order tolerance.

## Prerequisites

- Python 3.9+
- pip

## Setup

```bash
pip install fastapi uvicorn pytest httpx
```

## Start the Application

```bash
uvicorn main:app --reload
```

API is available at `http://localhost:8000`
Swagger docs at `http://localhost:8000/docs`

## Run Tests

```bash
pytest tests/ -v
```

## Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/events` | Submit a transaction event |
| GET | `/events/{id}` | Retrieve a single event by ID |
| GET | `/events?account={accountId}` | List events for an account (chronological order) |
| GET | `/accounts/{accountId}/balance` | Get current balance for an account |

## Design Decisions

- **Idempotency**: Events are keyed by `eventId`. Duplicate submissions return the original event with no side effects.
- **Out-of-order**: Events are stored as-received but sorted by `eventTimestamp` on retrieval and balance computation.
- **Thread safety**: A threading lock guards all writes to the in-memory store.
- **In-memory storage**: Uses plain Python dicts (no external DB required).
