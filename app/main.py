from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import check_password, current_user, get_db, hash_password, issue_token
from app.models import Restaurant, User

app = FastAPI(title="Twiggy Commerce API")

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Allergen = Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


class Profile(BaseModel):
    diet: Diet
    allergens: list[Allergen] = []  # unknown names are rejected, never ignored
    city: City
    budget: int = Field(500, gt=0)


class FullProfile(Profile):
    address: str = Field(min_length=3, max_length=300)


class Signup(FullProfile):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str = Field(max_length=128)


def city_centre(db: Session, city: str) -> tuple[float, float]:
    # No geocoding service: use the middle of that city's restaurants
    query = select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(Restaurant.city == city)
    lat, lng = db.execute(query).one()
    return lat, lng


def new_user(db: Session, profile: Profile, **extra) -> User:
    lat, lng = city_centre(db, profile.city)
    user = User(**profile.model_dump(include={"diet", "allergens", "city", "budget"}), lat=lat, lng=lng, **extra)
    db.add(user)
    db.flush()  # assigns user.id
    return user


def public(user: User) -> dict:
    fields = ["id", "email", "address", "city", "diet", "allergens", "budget"]
    return {f: getattr(user, f) for f in fields}


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    return {"ok": True}  # no database call, so pings don't wake Neon


@app.post("/api/signup")
def signup(body: Signup, db: Session = Depends(get_db)):
    try:
        user = new_user(db, body, email=body.email.lower(), address=body.address,
                        password_hash=hash_password(body.password))
    except IntegrityError:
        raise HTTPException(409, "Email already registered")
    token = issue_token(db, user)
    db.commit()
    return {"token": token}


@app.post("/api/login")
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    token = issue_token(db, user)
    db.commit()
    return {"token": token}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return public(user)


@app.put("/api/me")
def update_me(body: FullProfile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.city != user.city:
        user.lat, user.lng = city_centre(db, body.city)
    for field, value in body.model_dump().items():
        setattr(user, field, value)
    db.commit()
    return public(user)


@app.post("/api/eval/token")
def eval_token(body: Profile, db: Session = Depends(get_db)):
    """Required by the brief: a fresh user with this profile, plus a token."""
    user = new_user(db, body, address=f"Test address, {body.city}")
    token = issue_token(db, user)
    db.commit()
    return {"token": token}

from app.routes import register
register(app)

from app.mcp_server import register as register_mcp
register_mcp(app)

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.genie import router as genie_router

app.include_router(genie_router)
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")
