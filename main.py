from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, field_validator, model_validator
from typing import Optional, Dict, Any
from datetime import datetime
import threading

app = FastAPI(title="Event Ledger API", version="1.0.0")

# --- In-memory store ---
_lock = threading.Lock()
events_db: Dict[str, dict] = {}        # eventId -> event dict
accounts_db: Dict[str, list] = {}      # accountId -> list of eventIds


# --- Models ---
class EventPayload(BaseModel):
    eventId: str
    accountId: str
    type: str
    amount: float
    currency: str
    eventTimestamp: str
    metadata: Optional[Dict[str, Any]] = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, v):
        if v not in ("CREDIT", "DEBIT"):
            raise ValueError("type must be 'CREDIT' or 'DEBIT'")
        return v

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v):
        if v <= 0:
            raise ValueError("amount must be greater than 0")
        return v

    @field_validator("eventTimestamp")
    @classmethod
    def validate_timestamp(cls, v):
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("eventTimestamp must be a valid ISO 8601 datetime")
        return v

    @field_validator("eventId", "accountId", "currency")
    @classmethod
    def validate_non_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("field must not be empty")
        return v


# --- Endpoints ---

@app.post("/events", status_code=201)
def submit_event(payload: EventPayload):
    with _lock:
        # Idempotency: return existing event if already stored
        if payload.eventId in events_db:
            return events_db[payload.eventId]

        event = payload.model_dump()
        events_db[payload.eventId] = event

        if payload.accountId not in accounts_db:
            accounts_db[payload.accountId] = []
        accounts_db[payload.accountId].append(payload.eventId)

    return event


@app.get("/events/{event_id}")
def get_event(event_id: str):
    if event_id not in events_db:
        raise HTTPException(status_code=404, detail=f"Event '{event_id}' not found")
    return events_db[event_id]


@app.get("/events")
def list_events(account: str = Query(..., description="Account ID to filter events")):
    if account not in accounts_db:
        raise HTTPException(status_code=404, detail=f"Account '{account}' not found")

    event_ids = accounts_db[account]
    account_events = [events_db[eid] for eid in event_ids if eid in events_db]

    # Sort chronologically by eventTimestamp regardless of arrival order
    account_events.sort(
        key=lambda e: datetime.fromisoformat(e["eventTimestamp"].replace("Z", "+00:00"))
    )
    return account_events


@app.get("/accounts/{account_id}/balance")
def get_balance(account_id: str):
    if account_id not in accounts_db:
        raise HTTPException(status_code=404, detail=f"Account '{account_id}' not found")

    balance = 0.0
    for eid in accounts_db[account_id]:
        event = events_db[eid]
        if event["type"] == "CREDIT":
            balance += event["amount"]
        elif event["type"] == "DEBIT":
            balance -= event["amount"]

    return {
        "accountId": account_id,
        "balance": round(balance, 2),
        "currency": events_db[accounts_db[account_id][0]]["currency"] if accounts_db[account_id] else "USD"
    }
