"""The API. Open http://localhost:8001/docs to try it."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field

from . import auth, booking
from .db import create_tables, pool
from .seed import seed_once


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    create_tables()
    seed_once()
    yield
    pool.close()


app = FastAPI(title="Ticket booking", lifespan=lifespan)


@app.exception_handler(booking.BookingError)
async def booking_error(request, error):
    return JSONResponse(status_code=409, content={"detail": str(error)})


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class RegisterIn(LoginIn):
    name: str = Field(min_length=1, max_length=100)


class SeatsIn(BaseModel):
    seat_ids: list[int] = Field(min_length=1, max_length=booking.MAX_SEATS)


class EventIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    venue: str = Field(min_length=1, max_length=100)
    starts_at: AwareDatetime  # must include a time zone
    price_paise: int = Field(ge=0, le=10_000_000)
    rows: int = Field(ge=1, le=26)
    seats_per_row: int = Field(ge=1, le=12)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=100)


def current_user(authorization: str = Header(default="")) -> dict:
    user = auth.user_from_token(authorization.removeprefix("Bearer "))
    if not user:
        raise HTTPException(401, "Please log in")
    return user


def organiser_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "organiser":
        raise HTTPException(403, "Organisers only")
    return user


@app.post("/register")
def register(body: RegisterIn):
    result = auth.register(body.name, body.email, body.password)
    if not result:
        raise HTTPException(409, "This email is already registered")
    return result


@app.post("/login")
def login(body: LoginIn):
    result = auth.login(body.email, body.password)
    if not result:
        raise HTTPException(401, "Wrong email or password")
    return result


@app.get("/events")
def events(user: dict = Depends(current_user)):
    return booking.list_events()


@app.post("/events")
def create_event(body: EventIn, user: dict = Depends(organiser_only)):
    return {"id": booking.create_event(user["id"], **body.model_dump())}


@app.get("/events/{event_id}/seats")
def seats(event_id: int, user: dict = Depends(current_user)):
    return booking.list_seats(user["id"], event_id)


@app.post("/events/{event_id}/hold")
def hold(event_id: int, body: SeatsIn, user: dict = Depends(current_user)):
    return booking.hold_seats(user["id"], event_id, body.seat_ids)


@app.post("/events/{event_id}/buy")
def buy(event_id: int, body: SeatsIn, user: dict = Depends(current_user)):
    return booking.buy_seats(user["id"], event_id, body.seat_ids)


@app.get("/tickets")
def tickets(user: dict = Depends(current_user)):
    return booking.my_tickets(user["id"])


@app.get("/sales")
def sales(user: dict = Depends(organiser_only)):
    return booking.sales(user["id"])


@app.post("/check-in")
def check_in(body: CodeIn, user: dict = Depends(organiser_only)):
    return booking.check_in(user["id"], body.code)
