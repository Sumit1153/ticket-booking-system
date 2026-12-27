# Ticket booking without double booking

Users pick seats, hold them for 5 minutes, pay (demo) and get a QR ticket.
Organisers create events, see sales and check tickets in.

**Built with:** PostgreSQL, FastAPI, Streamlit, Docker

## Run it

1. Install Docker Desktop and open it.
2. In this folder, run `docker compose up --build`
3. Open http://localhost:8502 (the API docs are at http://localhost:8001/docs)

| Account | Password | Role |
|---|---|---|
| asha@example.com | demo1234 | customer |
| ravi@example.com | demo1234 | customer |
| organiser@example.com | demo1234 | organiser |

To see the locking, open two browsers as Asha and Ravi and hold the same seat.

## The hard part: two people, one seat

Without protection, two people can both read "free" and both book. This project stops that in two ways:

1. **Row locks.** `SELECT ... FOR UPDATE` in `app/booking.py` makes the second person wait, then see the new value.
2. **A database rule.** `tickets.seat_id` is `UNIQUE`, so a second ticket for a seat is impossible.

Seats are always locked in id order, so two people who want the same seats cannot deadlock.

## Tests

    docker compose exec api python -m pytest
    docker compose exec api python load_test.py

The second command makes 200 users go for one seat at once. Exactly one should succeed.
Both commands add test users and events to the database.
Write your own result here: **1 booked, 199 refused, __ seconds**.

## Limits

- Payment is a demo button. No money moves.
- The QR code is read with a USB scanner or typed in; there is no camera scanner.
- The demo passwords are public, so change `app/seed.py` before putting this online.
- There is no limit on login attempts.
