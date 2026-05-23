import pytest
from fastapi.testclient import TestClient
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from main import app, events_db, accounts_db

client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_db():
    """Reset in-memory DB before each test."""
    events_db.clear()
    accounts_db.clear()
    yield
    events_db.clear()
    accounts_db.clear()


# --- Helpers ---
def post_event(**overrides):
    base = {
        "eventId": "evt-001",
        "accountId": "acct-123",
        "type": "CREDIT",
        "amount": 150.00,
        "currency": "USD",
        "eventTimestamp": "2026-05-15T14:02:11Z",
        "metadata": {"source": "test"}
    }
    base.update(overrides)
    return client.post("/events", json=base)


# -----------------------------------------------------------------------
# 1. Basic happy-path
# -----------------------------------------------------------------------

def test_submit_event_success():
    res = post_event()
    assert res.status_code == 201
    assert res.json()["eventId"] == "evt-001"


def test_get_event_by_id():
    post_event()
    res = client.get("/events/evt-001")
    assert res.status_code == 200
    assert res.json()["accountId"] == "acct-123"


def test_get_event_not_found():
    res = client.get("/events/nonexistent")
    assert res.status_code == 404


# -----------------------------------------------------------------------
# 2. Idempotency
# -----------------------------------------------------------------------

def test_duplicate_submission_returns_original():
    res1 = post_event()
    res2 = post_event()
    assert res1.status_code == 201
    assert res2.status_code == 201
    assert res1.json() == res2.json()


def test_duplicate_does_not_alter_balance():
    post_event(eventId="evt-001", amount=100.0, type="CREDIT")
    post_event(eventId="evt-001", amount=100.0, type="CREDIT")  # duplicate
    res = client.get("/accounts/acct-123/balance")
    assert res.json()["balance"] == 100.0   # NOT 200


def test_duplicate_does_not_create_extra_events():
    post_event(eventId="evt-001")
    post_event(eventId="evt-001")
    res = client.get("/events?account=acct-123")
    assert len(res.json()) == 1


# -----------------------------------------------------------------------
# 3. Out-of-order tolerance
# -----------------------------------------------------------------------

def test_events_listed_in_chronological_order():
    post_event(eventId="evt-late",  eventTimestamp="2026-05-15T16:00:00Z", amount=50.0)
    post_event(eventId="evt-early", eventTimestamp="2026-05-15T10:00:00Z", amount=30.0)
    post_event(eventId="evt-mid",   eventTimestamp="2026-05-15T13:00:00Z", amount=20.0)

    res = client.get("/events?account=acct-123")
    timestamps = [e["eventTimestamp"] for e in res.json()]
    assert timestamps == sorted(timestamps)


def test_balance_correct_regardless_of_arrival_order():
    post_event(eventId="evt-c1", type="CREDIT", amount=200.0, eventTimestamp="2026-05-15T08:00:00Z")
    post_event(eventId="evt-d1", type="DEBIT",  amount=50.0,  eventTimestamp="2026-05-15T06:00:00Z")
    post_event(eventId="evt-c2", type="CREDIT", amount=75.0,  eventTimestamp="2026-05-15T07:00:00Z")

    res = client.get("/accounts/acct-123/balance")
    # 200 + 75 - 50 = 225
    assert res.json()["balance"] == 225.0


# -----------------------------------------------------------------------
# 4. Balance computation
# -----------------------------------------------------------------------

def test_balance_credits_and_debits():
    post_event(eventId="e1", type="CREDIT", amount=500.0)
    post_event(eventId="e2", type="DEBIT",  amount=200.0)
    post_event(eventId="e3", type="CREDIT", amount=100.0)

    res = client.get("/accounts/acct-123/balance")
    assert res.json()["balance"] == 400.0


def test_balance_account_not_found():
    res = client.get("/accounts/ghost-acct/balance")
    assert res.status_code == 404


def test_balance_only_credits():
    post_event(eventId="e1", type="CREDIT", amount=300.0)
    res = client.get("/accounts/acct-123/balance")
    assert res.json()["balance"] == 300.0


def test_balance_negative_result():
    post_event(eventId="e1", type="DEBIT",  amount=500.0)
    post_event(eventId="e2", type="CREDIT", amount=100.0)
    res = client.get("/accounts/acct-123/balance")
    assert res.json()["balance"] == -400.0


# -----------------------------------------------------------------------
# 5. Validation & error cases
# -----------------------------------------------------------------------

def test_missing_required_field():
    res = client.post("/events", json={
        "accountId": "acct-123",
        "type": "CREDIT",
        "amount": 100.0,
        "currency": "USD",
        "eventTimestamp": "2026-05-15T14:00:00Z"
        # eventId missing
    })
    assert res.status_code == 422


def test_invalid_event_type():
    res = post_event(type="TRANSFER")
    assert res.status_code == 422
    assert "CREDIT" in res.text or "DEBIT" in res.text


def test_zero_amount_rejected():
    res = post_event(amount=0)
    assert res.status_code == 422


def test_negative_amount_rejected():
    res = post_event(amount=-50.0)
    assert res.status_code == 422


def test_invalid_timestamp_rejected():
    res = post_event(eventTimestamp="not-a-date")
    assert res.status_code == 422


def test_list_events_account_not_found():
    res = client.get("/events?account=nobody")
    assert res.status_code == 404


def test_list_events_missing_account_param():
    res = client.get("/events")
    assert res.status_code == 422


# -----------------------------------------------------------------------
# 6. Multiple accounts isolation
# -----------------------------------------------------------------------

def test_accounts_are_isolated():
    post_event(eventId="e1", accountId="acct-A", amount=100.0, type="CREDIT")
    post_event(eventId="e2", accountId="acct-B", amount=999.0, type="CREDIT")

    bal_a = client.get("/accounts/acct-A/balance").json()["balance"]
    bal_b = client.get("/accounts/acct-B/balance").json()["balance"]

    assert bal_a == 100.0
    assert bal_b == 999.0


def test_events_filtered_by_account():
    post_event(eventId="e1", accountId="acct-A")
    post_event(eventId="e2", accountId="acct-B")

    res = client.get("/events?account=acct-A")
    assert len(res.json()) == 1
    assert res.json()[0]["accountId"] == "acct-A"
