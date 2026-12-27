"""200 people try to take the SAME seat at the same moment.

Start the app first, then run:  python load_test.py
It creates its own test event and 200 test users.
"""
import os
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

API = os.getenv("API_URL", "http://localhost:8001")
PEOPLE = 200


def post(path: str, body: dict, token: str = "") -> requests.Response:
    return requests.post(API + path, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=120)


def main() -> None:
    organiser = post("/login", {"email": "organiser@example.com", "password": "demo1234"}).json()["token"]
    event = post("/events", {
        "name": "Load test", "venue": "Test", "price_paise": 10000, "rows": 1, "seats_per_row": 1,
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
    }, organiser).json()["id"]
    seat = requests.get(
        f"{API}/events/{event}/seats", headers={"Authorization": f"Bearer {organiser}"}, timeout=30
    ).json()[0]["id"]

    print(f"Creating {PEOPLE} test users...")
    run = uuid.uuid4().hex[:8]
    with ThreadPoolExecutor(10) as threads:
        tokens = list(threads.map(
            lambda n: post("/register", {
                "name": f"User {n}", "email": f"load-{run}-{n}@example.com", "password": "loadtest1",
            }).json()["token"],
            range(PEOPLE),
        ))

    start_line = threading.Barrier(PEOPLE)  # everyone waits here, then starts together

    def try_to_book(token: str) -> str:
        start_line.wait()
        held = post(f"/events/{event}/hold", {"seat_ids": [seat]}, token)
        if held.status_code != 200:
            return f"refused ({held.status_code})"
        bought = post(f"/events/{event}/buy", {"seat_ids": [seat]}, token)
        return "BOOKED" if bought.status_code == 200 else f"buy failed ({bought.status_code})"

    print(f"{PEOPLE} people are trying to book seat A1...")
    started = time.perf_counter()
    with ThreadPoolExecutor(PEOPLE) as threads:
        results = Counter(threads.map(try_to_book, tokens))
    print(f"Finished in {time.perf_counter() - started:.1f} seconds: {dict(results)}")

    ok = results["BOOKED"] == 1 and results["refused (409)"] == PEOPLE - 1
    print("PASS: exactly one person got the seat." if ok else "FAIL: check the results above.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
