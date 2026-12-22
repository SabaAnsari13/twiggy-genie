import json
from datetime import time
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal, engine
from app.models import Base, Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def upsert(session, model, rows):
    """Insert rows; if an id already exists, update it. Safe to run twice."""
    stmt = insert(model)
    updates = {c.name: stmt.excluded[c.name] for c in model.__table__.columns if c.name != "id"}
    session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=updates), rows)


def main():
    Base.metadata.create_all(engine)  # creates only the tables that are missing

    restaurants = load("restaurants.json")
    for r in restaurants:
        opens, closes = r.pop("open_hours").split("-")
        r["opens"] = time.fromisoformat(opens)
        r["closes"] = time.fromisoformat(closes)
    dishes = load("dishes.json")

    with SessionLocal.begin() as session:  # one transaction: all or nothing
        upsert(session, Restaurant, restaurants)
        upsert(session, Dish, dishes)

    print(f"Seeded {len(restaurants)} restaurants and {len(dishes)} dishes")


if __name__ == "__main__":
    main()
