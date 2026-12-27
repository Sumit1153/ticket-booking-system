from concurrent.futures import ThreadPoolExecutor

import pytest

from app import booking
from app.booking import BookingError
from app.db import pool


def test_hold_then_buy(make_user, event):
    user = make_user()
    booking.hold_seats(user, event["id"], event["seats"][:2])
    booking.buy_seats(user, event["id"], event["seats"][:2])
    assert len(booking.my_tickets(user)) == 2
    report = booking.sales(event["organiser"])[0]
    assert (report["sold"], report["revenue_paise"]) == (2, 20000)


def test_cannot_take_a_held_or_sold_seat(make_user, event):
    first, second = make_user(), make_user()
    seat = event["seats"][:1]
    booking.hold_seats(first, event["id"], seat)
    with pytest.raises(BookingError):
        booking.hold_seats(second, event["id"], seat)
    with pytest.raises(BookingError):
        booking.buy_seats(second, event["id"], seat)
    booking.buy_seats(first, event["id"], seat)
    with pytest.raises(BookingError):
        booking.hold_seats(second, event["id"], seat)


def test_expired_hold_frees_the_seat(make_user, event):
    first, second = make_user(), make_user()
    seat = event["seats"][:1]
    booking.hold_seats(first, event["id"], seat)
    with pool.connection() as conn:
        conn.execute("UPDATE seats SET held_until = now() - interval '1 second' WHERE id = %s", (seat[0],))
    with pytest.raises(BookingError):
        booking.buy_seats(first, event["id"], seat)
    booking.hold_seats(second, event["id"], seat)


def test_all_seats_or_none(make_user, event):
    a, b = make_user(), make_user()
    booking.hold_seats(a, event["id"], [event["seats"][1]])
    with pytest.raises(BookingError):
        booking.hold_seats(b, event["id"], event["seats"][:2])
    states = [s["state"] for s in booking.list_seats(b, event["id"])]
    assert states == ["free", "held", "free", "free"]


def test_new_hold_replaces_old_one(make_user, event):
    user = make_user()
    booking.hold_seats(user, event["id"], event["seats"][:2])
    booking.hold_seats(user, event["id"], event["seats"][1:3])
    states = [s["state"] for s in booking.list_seats(user, event["id"])]
    assert states == ["free", "mine", "mine", "free"]


def test_forty_people_one_seat(make_user, event):
    users = [make_user() for _ in range(40)]

    def attempt(user):
        try:
            booking.hold_seats(user, event["id"], event["seats"][:1])
            booking.buy_seats(user, event["id"], event["seats"][:1])
            return True
        except BookingError:
            return False

    with ThreadPoolExecutor(40) as threads:
        assert sum(threads.map(attempt, users)) == 1


def test_overlapping_seats_do_not_deadlock(make_user, event):
    users = [make_user() for _ in range(30)]
    a, b, c, d = event["seats"]
    choices = [[a, b], [b, a], [c, b], [d, a], [b, c, d]]

    def attempt(n):
        try:
            booking.hold_seats(users[n], event["id"], choices[n % 5])
            booking.hold_seats(users[n], event["id"], choices[(n + 1) % 5])
        except BookingError:
            pass

    with ThreadPoolExecutor(30) as threads:
        list(threads.map(attempt, range(30)))  # any database error would fail the test


def test_ticket_works_once_and_only_for_its_organiser(make_user, event):
    user = make_user()
    booking.hold_seats(user, event["id"], event["seats"][:1])
    code = booking.buy_seats(user, event["id"], event["seats"][:1])[0]["code"]
    with pytest.raises(BookingError):
        booking.check_in(make_user("organiser"), code)
    booking.check_in(event["organiser"], code)
    with pytest.raises(BookingError):
        booking.check_in(event["organiser"], code)
