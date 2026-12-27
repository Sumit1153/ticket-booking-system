import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import booking
from app.db import create_tables, pool


@pytest.fixture(scope="session", autouse=True)
def database():
    pool.open()
    create_tables()
    yield
    pool.close()


@pytest.fixture
def make_user():
    def _make(role="customer"):
        with pool.connection() as conn:
            return conn.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES ('Test', %s, 'x:x', %s) RETURNING id",
                (f"{uuid.uuid4().hex}@test.local", role),
            ).fetchone()["id"]
    return _make


@pytest.fixture
def event(make_user):
    """A new event with 1 row of 4 seats: {'id', 'organiser', 'seats'}"""
    organiser = make_user("organiser")
    starts = datetime.now(timezone.utc) + timedelta(days=1)
    event_id = booking.create_event(organiser, "Test event", "Hall", starts, 10000, 1, 4)
    seats = [s["id"] for s in booking.list_seats(organiser, event_id)]
    return {"id": event_id, "organiser": organiser, "seats": seats}
