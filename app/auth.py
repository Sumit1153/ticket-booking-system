"""Simple login: hashed passwords and random session tokens."""
import hashlib
import hmac
import secrets

from .db import pool


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    """Return a new token. Only its hash is stored, so a leaked table is not usable."""
    token = secrets.token_urlsafe(32)
    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) "
            "VALUES (%s, %s, now() + interval '1 day')",
            (_token_hash(token), user_id),
        )
    return token


def register(name: str, email: str, password: str) -> dict | None:
    """Create a customer. Returns None if the email is already used."""
    with pool.connection() as conn:
        user = conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'customer') "
            "ON CONFLICT (email) DO NOTHING RETURNING id",
            (name.strip(), email.strip().lower(), hash_password(password)),
        ).fetchone()
    if not user:
        return None
    return {"token": create_session(user["id"]), "name": name.strip(), "role": "customer"}


def login(email: str, password: str) -> dict | None:
    with pool.connection() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE email = %s", (email.strip().lower(),)
        ).fetchone()
    if not user or not check_password(password, user["password_hash"]):
        return None
    return {"token": create_session(user["id"]), "name": user["name"], "role": user["role"]}


def user_from_token(token: str) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT u.id, u.name, u.email, u.role FROM sessions s "
            "JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()",
            (_token_hash(token),),
        ).fetchone()
