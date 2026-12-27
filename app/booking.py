"""Booking rules and SQL. The important part is hold_seats().

Why locking is needed: without it, two people can both read "seat is free"
at the same moment and both take it. SELECT ... FOR UPDATE makes the second
person wait until the first one is finished, and then see the new value.
"""
import secrets
from datetime import datetime

from .db import pool

HOLD_MINUTES = 5
MAX_SEATS = 6


class BookingError(Exception):
    """A problem the user should be told about."""


def _lock_seats(conn, event_id: int, seat_ids: list[int]) -> list[dict]:
    """Lock the seats until this transaction ends, and return their current state.

    ORDER BY id matters: everyone locks in the same order, so two people who
    want the same two seats cannot block each other forever (a deadlock).
    clock_timestamp() is the real time NOW; now() would be the time when the
    transaction started, which is too old if we had to wait for the lock.
    """
    seat_ids = sorted(set(seat_ids))
    if not 1 <= len(seat_ids) <= MAX_SEATS:
        raise BookingError(f"Choose between 1 and {MAX_SEATS} seats.")
    event = conn.execute(
        "SELECT starts_at > now() AS open FROM events WHERE id = %s", (event_id,)
    ).fetchone()
    if not event:
        raise BookingError("This event does not exist.")
    if not event["open"]:
        raise BookingError("Booking is closed because the event has started.")
    seats = conn.execute(
        "SELECT id, sold, held_by, held_until FROM seats "
        "WHERE event_id = %s AND id = ANY(%s) ORDER BY id FOR UPDATE",
        (event_id, seat_ids),
    ).fetchall()
    if len(seats) != len(seat_ids):
        raise BookingError("One of these seats does not exist.")
    now = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
    for seat in seats:
        seat["held"] = seat["held_until"] is not None and seat["held_until"] > now
    return seats


def hold_seats(user_id: int, event_id: int, seat_ids: list[int]) -> dict:
    """Reserve seats for a few minutes. All seats are held, or none."""
    with pool.connection() as conn:
        seats = _lock_seats(conn, event_id, seat_ids)
        for seat in seats:
            if seat["sold"] or (seat["held"] and seat["held_by"] != user_id):
                raise BookingError("Someone else just took one of these seats.")
        # A new choice replaces the old one, so nobody can hold a whole hall.
        # SKIP LOCKED: do not wait for old seats that another transaction is using.
        conn.execute(
            "UPDATE seats SET held_by = NULL, held_until = NULL WHERE id IN ("
            " SELECT id FROM seats WHERE event_id = %s AND held_by = %s AND NOT sold"
            " ORDER BY id FOR UPDATE SKIP LOCKED)",
            (event_id, user_id),
        )
        conn.execute(
            "UPDATE seats SET held_by = %s, "
            "held_until = clock_timestamp() + %s * interval '1 minute' WHERE id = ANY(%s)",
            (user_id, HOLD_MINUTES, [s["id"] for s in seats]),
        )
    return {"held": [s["id"] for s in seats], "minutes": HOLD_MINUTES}


def buy_seats(user_id: int, event_id: int, seat_ids: list[int]) -> list[dict]:
    """Turn held seats into tickets. Payment is a demo: no money moves."""
    with pool.connection() as conn:
        seats = _lock_seats(conn, event_id, seat_ids)
        for seat in seats:
            if seat["sold"] or not seat["held"] or seat["held_by"] != user_id:
                raise BookingError("Your hold on these seats has ended. Please choose again.")
        price = conn.execute(
            "SELECT price_paise FROM events WHERE id = %s", (event_id,)
        ).fetchone()["price_paise"]
        tickets = []
        for seat in seats:
            code = secrets.token_urlsafe(12)  # random, so it cannot be guessed
            conn.execute(
                "INSERT INTO tickets (seat_id, user_id, code, price_paise) VALUES (%s, %s, %s, %s)",
                (seat["id"], user_id, code, price),
            )
            tickets.append({"seat_id": seat["id"], "code": code})
        conn.execute(
            "UPDATE seats SET sold = TRUE, held_by = NULL, held_until = NULL WHERE id = ANY(%s)",
            ([s["id"] for s in seats],),
        )
    return tickets


def list_events() -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT e.id, e.name, e.venue, e.starts_at, e.price_paise, "
            "COUNT(s.id) FILTER (WHERE NOT s.sold) AS seats_left "
            "FROM events e JOIN seats s ON s.event_id = e.id "
            "WHERE e.starts_at > now() GROUP BY e.id ORDER BY e.starts_at, e.id"
        ).fetchall()


def list_seats(user_id: int, event_id: int) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, row_no, seat_no, CASE "
            "WHEN sold THEN 'sold' "
            "WHEN held_until > now() AND held_by = %s THEN 'mine' "
            "WHEN held_until > now() THEN 'held' ELSE 'free' END AS state "
            "FROM seats WHERE event_id = %s ORDER BY row_no, seat_no",
            (user_id, event_id),
        ).fetchall()


def my_tickets(user_id: int) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT t.code, t.price_paise, t.used_at IS NOT NULL AS used, s.row_no, s.seat_no, "
            "e.name AS event, e.venue, e.starts_at "
            "FROM tickets t JOIN seats s ON s.id = t.seat_id JOIN events e ON e.id = s.event_id "
            "WHERE t.user_id = %s ORDER BY t.id DESC",
            (user_id,),
        ).fetchall()


def create_event(
    organiser_id: int, name: str, venue: str, starts_at: datetime,
    price_paise: int, rows: int, seats_per_row: int,
) -> int:
    with pool.connection() as conn:
        event_id = conn.execute(
            "INSERT INTO events (organiser_id, name, venue, starts_at, price_paise) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (organiser_id, name, venue, starts_at, price_paise),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO seats (event_id, row_no, seat_no) "
            "SELECT %s, r, n FROM generate_series(1, %s) r, generate_series(1, %s) n",
            (event_id, rows, seats_per_row),
        )
    return event_id


def sales(organiser_id: int) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT e.id, e.name, COUNT(s.id) AS seats, COUNT(t.id) AS sold, "
            "COUNT(t.used_at) AS checked_in, COALESCE(SUM(t.price_paise), 0)::bigint AS revenue_paise "
            "FROM events e JOIN seats s ON s.event_id = e.id LEFT JOIN tickets t ON t.seat_id = s.id "
            "WHERE e.organiser_id = %s GROUP BY e.id ORDER BY e.id DESC",
            (organiser_id,),
        ).fetchall()


def check_in(organiser_id: int, code: str) -> dict:
    """Accept a ticket once. Checking and marking happen in one UPDATE."""
    with pool.connection() as conn:
        ticket = conn.execute(
            "UPDATE tickets t SET used_at = now() FROM seats s, events e "
            "WHERE t.code = %s AND t.used_at IS NULL "
            "AND s.id = t.seat_id AND e.id = s.event_id AND e.organiser_id = %s "
            "RETURNING e.name AS event, s.row_no, s.seat_no",
            (code.strip(), organiser_id),
        ).fetchone()
    if not ticket:
        raise BookingError("Not valid: wrong code, already used, or for another organiser's event.")
    return ticket
