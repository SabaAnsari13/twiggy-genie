import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Token, User

bearer = HTTPBearer(auto_error=False)


def get_db():
    with SessionLocal() as session:
        yield session


def hash_password(password: str) -> str:
    # scrypt is deliberately slow; the random salt makes equal passwords differ
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    attempt = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(attempt.hex(), digest)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)  # only the caller ever sees this
    db.add(Token(token_hash=token_hash(token), user_id=user.id))
    return token


def user_for_token(db: Session, token: str) -> User | None:
    row = db.get(Token, token_hash(token))  # the MCP server will reuse this
    return db.get(User, row.user_id) if row else None


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    user = user_for_token(db, creds.credentials) if creds else None
    if user is None:
        raise HTTPException(401, "Missing or invalid token")
    return user
