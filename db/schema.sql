CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('customer', 'organiser'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INT NOT NULL REFERENCES users(id),
    expires_at TIMESTAMPTZ NOT NULL
);

-- Money is stored in paise (Rs 499.00 = 49900) to avoid decimal rounding errors.
CREATE TABLE IF NOT EXISTS events (
    id           SERIAL PRIMARY KEY,
    organiser_id INT NOT NULL REFERENCES users(id),
    name         TEXT NOT NULL,
    venue        TEXT NOT NULL,
    starts_at    TIMESTAMPTZ NOT NULL,
    price_paise  INT NOT NULL CHECK (price_paise >= 0)
);

CREATE TABLE IF NOT EXISTS seats (
    id         SERIAL PRIMARY KEY,
    event_id   INT NOT NULL REFERENCES events(id),
    row_no     INT NOT NULL,
    seat_no    INT NOT NULL,
    sold       BOOLEAN NOT NULL DEFAULT FALSE,
    held_by    INT REFERENCES users(id),
    held_until TIMESTAMPTZ,
    UNIQUE (event_id, row_no, seat_no)
);

-- UNIQUE on seat_id is the last safety net: even if the Python code had a bug,
-- PostgreSQL would refuse a second ticket for the same seat.
CREATE TABLE IF NOT EXISTS tickets (
    id          SERIAL PRIMARY KEY,
    seat_id     INT NOT NULL UNIQUE REFERENCES seats(id),
    user_id     INT NOT NULL REFERENCES users(id),
    code        TEXT NOT NULL UNIQUE,
    price_paise INT NOT NULL,
    bought_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    used_at     TIMESTAMPTZ
);
