"""Demo data, added only once."""
from datetime import datetime, timedelta, timezone

from .auth import hash_password
from .booking import create_event
from .db import pool

USERS = [
    ("Asha", "asha@example.com", "customer"),
    ("Ravi", "ravi@example.com", "customer"),
    ("Meera (organiser)", "organiser@example.com", "organiser"),
]


def seed_once() -> None:
    with pool.connection() as conn:
        if conn.execute("SELECT 1 AS x FROM users WHERE email = 'asha@example.com'").fetchone():
            return
        for name, email, role in USERS:
            user = conn.execute(
                "INSERT INTO users (name, email, password_hash, role) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (name, email, hash_password("demo1234"), role),
            ).fetchone()
    organiser_id = user["id"]  # the last user above
    soon = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    create_event(organiser_id, "Indie Music Night", "City Hall", soon + timedelta(days=20), 49900, 6, 8)
    create_event(organiser_id, "Stand-up Comedy", "Studio 5", soon + timedelta(days=35), 29900, 4, 8)
