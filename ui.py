"""Streamlit screens: booking for customers, sales and check-in for organisers."""
import io
import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import qrcode
import requests
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8001")
ZONE = ZoneInfo("Asia/Kolkata")
st.set_page_config(page_title="Ticket booking", page_icon="🎟️")


def call(method: str, path: str, **kwargs):
    headers = {"Authorization": f"Bearer {st.session_state.get('token', '')}"}
    try:
        response = requests.request(method, API + path, headers=headers, timeout=90, **kwargs)
    except requests.RequestException:
        st.error("Cannot reach the API. Is it running?")
        st.stop()
    if response.status_code == 401 and path not in ("/login", "/register"):
        st.session_state.clear()
        st.rerun()
    if not response.ok:
        detail = response.json().get("detail") if "json" in response.headers.get("content-type", "") else None
        # FastAPI sends a list when a field is invalid, and a string for our own errors.
        st.error(detail if isinstance(detail, str) else "Please check the values you entered.")
        return None
    return response.json()


def when(text: str) -> str:
    return datetime.fromisoformat(text).astimezone(ZONE).strftime("%d %b %Y, %I:%M %p")


def seat_name(seat: dict) -> str:
    return f"{chr(64 + seat['row_no'])}{seat['seat_no']}"  # row 1, seat 4 -> A4


def rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def login_page():
    st.title("Ticket booking")
    login_tab, register_tab = st.tabs(["Log in", "Create account"])
    with login_tab, st.form("login"):
        email = st.text_input("Email", "asha@example.com")
        password = st.text_input("Password", type="password", help="Demo password: demo1234")
        if st.form_submit_button("Log in"):
            user = call("POST", "/login", json={"email": email, "password": password})
            if user:
                st.session_state.update(user)
                st.rerun()
    with register_tab, st.form("register"):
        name = st.text_input("Name")
        email = st.text_input("Email", key="new_email")
        password = st.text_input("Password (8 or more characters)", type="password")
        if st.form_submit_button("Create account"):
            user = call("POST", "/register", json={"name": name, "email": email, "password": password})
            if user:
                st.session_state.update(user)
                st.rerun()
    st.caption("Demo accounts: asha@example.com, ravi@example.com, organiser@example.com. Password: demo1234")


def booking_tab():
    events = call("GET", "/events") or []
    if not events:
        st.info("There are no upcoming events.")
        return
    by_id = {e["id"]: e for e in events}
    # Keep changing numbers (seats left) out of the label, or Streamlit resets the choice.
    event_id = st.selectbox(
        "Event", list(by_id), format_func=lambda i: f"{by_id[i]['name']} · {rupees(by_id[i]['price_paise'])}"
    )
    event = by_id[event_id]
    st.caption(f"{event['venue']} · {when(event['starts_at'])} · {event['seats_left']} seats left")
    path = f"/events/{event['id']}"
    seats = call("GET", path + "/seats") or []
    mine = [s for s in seats if s["state"] == "mine"]

    st.write("**Choose up to 6 seats** (grey = taken, ✓ = held for you)")
    chosen = []
    for row_no in sorted({s["row_no"] for s in seats}):
        row = [s for s in seats if s["row_no"] == row_no]
        for column, seat in zip(st.columns(len(row)), row):
            label = seat_name(seat) + (" ✓" if seat["state"] == "mine" else "")
            taken = seat["state"] in ("sold", "held")
            if column.checkbox(label, key=f"seat{seat['id']}", disabled=taken) and not taken:
                chosen.append(seat["id"])

    hold, refresh = st.columns(2)
    if hold.button("Hold seats for 5 minutes", disabled=not chosen, type="primary"):
        if call("POST", path + "/hold", json={"seat_ids": chosen}):
            st.rerun()
    if refresh.button("Refresh seats"):
        st.rerun()

    if mine:
        total = rupees(event["price_paise"] * len(mine))
        st.success(f"Held for you: {', '.join(seat_name(s) for s in mine)}. Total: {total}")
        if st.button(f"Pay {total} (demo, no real money)"):
            if call("POST", path + "/buy", json={"seat_ids": [s["id"] for s in mine]}):
                st.toast("Booked! Open the My tickets tab.")
                st.rerun()


def tickets_tab():
    tickets = call("GET", "/tickets") or []
    if not tickets:
        st.info("You have no tickets yet.")
    for t in tickets:
        with st.container(border=True):
            info, picture = st.columns([3, 1])
            info.write(f"**{t['event']}** · seat {seat_name(t)}")
            info.caption(f"{t['venue']} · {when(t['starts_at'])}" + (" · used" if t["used"] else ""))
            info.code(t["code"])
            image = io.BytesIO()
            qrcode.make(t["code"]).save(image)
            picture.image(image.getvalue())


def organiser_page():
    st.title("Organiser")
    sales_tab, check_tab, new_tab = st.tabs(["Sales", "Check in", "New event"])
    with sales_tab:
        for e in call("GET", "/sales") or []:
            with st.container(border=True):
                st.write(f"**{e['name']}**")
                sold, revenue, entered = st.columns(3)
                sold.metric("Sold", f"{e['sold']} of {e['seats']}")
                revenue.metric("Revenue", rupees(e["revenue_paise"]))
                entered.metric("Checked in", e["checked_in"])
    with check_tab, st.form("check", clear_on_submit=True):
        code = st.text_input("Ticket code", help="A USB QR scanner types the code here for you")
        if st.form_submit_button("Check in") and code:
            result = call("POST", "/check-in", json={"code": code})
            if result:
                st.success(f"Welcome! {result['event']}, seat {seat_name(result)}")
    with new_tab, st.form("event"):
        name = st.text_input("Name")
        venue = st.text_input("Venue")
        day = st.date_input("Date", date.today() + timedelta(days=30))
        start = st.time_input("Start time", time(19, 0))
        price = st.number_input("Price in rupees", 0, 100_000, 499)
        rows = st.number_input("Rows", 1, 26, 5)
        per_row = st.number_input("Seats per row", 1, 12, 8)
        if st.form_submit_button("Create event"):
            starts_at = datetime.combine(day, start, tzinfo=ZONE).isoformat()
            if call("POST", "/events", json={
                "name": name, "venue": venue, "starts_at": starts_at,
                "price_paise": price * 100, "rows": rows, "seats_per_row": per_row,
            }):
                st.success("Event created.")


if "token" not in st.session_state:
    login_page()
else:
    st.sidebar.write(f"Logged in as **{st.session_state['name']}**")
    if st.sidebar.button("Log out"):
        st.session_state.clear()
        st.rerun()
    if st.session_state["role"] == "organiser":
        organiser_page()
    else:
        st.title("Ticket booking")
        book, mine = st.tabs(["Book", "My tickets"])
        with book:
            booking_tab()
        with mine:
            tickets_tab()
