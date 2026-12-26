"""Guardrail tests (M5). No database and no Groq. Run: python -m tests.test_guardrails"""
import json
import os
from datetime import time
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, patch

os.environ["TEST_TIME"] = "13:00"  # so opening hours do not affect the tests

from app import commerce, genie

DATA = Path(__file__).resolve().parent.parent / "data"
load = lambda name: json.loads((DATA / name).read_text(encoding="utf-8"))
dishes = [Obj(**d) for d in load("dishes.json")]
restaurants = [Obj(**r, opens=time(10), closes=time(23)) for r in load("restaurants.json")]


def user(diet="nonveg", allergens=(), city="Bengaluru"):
    return Obj(id=1, diet=diet, allergens=list(allergens), city=city, lat=12.97, lng=77.59)


def blocked(call):
    """True if the call was refused by a rule."""
    try:
        call()
    except commerce.RuleError:
        return True
    return False


def test_allergen_and_diet_cannot_be_added():
    for d in dishes:
        r = next(r for r in restaurants if r.id == d.restaurant_id)
        db = MagicMock()
        db.get.side_effect = lambda model, key: d if key == d.id else r if key == r.id else None
        bad_users = [user(allergens=[a], city=r.city) for a in d.allergens]
        if d.veg_type != "veg":
            bad_users.append(user("veg", city=r.city))
        if d.veg_type != "veg" or not d.jain_friendly:
            bad_users.append(user("jain", city=r.city))
        for u in bad_users:
            assert blocked(lambda: commerce.set_item(db, u, d.id, 1)), d.id


def test_above_2000_needs_second_confirmation():
    snapshot = {"items": [], "total": 2500, "address": "x"}
    db = MagicMock()
    db.get.return_value = Obj(user_id=1, used_at=None, snapshot=snapshot,
                              expires_at=commerce.now().replace(year=2100))
    with patch.object(commerce, "checked_cart", return_value=(snapshot, {})):
        assert blocked(lambda: commerce.place(db, user(), "abc"))
    db.add.assert_not_called()  # no order was created


def test_descriptions_never_reach_the_model():
    for r in restaurants:
        own = [d for d in dishes if d.restaurant_id == r.id]
        db = MagicMock()
        db.get.return_value = r
        db.scalars.return_value.all.return_value = own
        db.execute.return_value.all.return_value = [(d, r) for d in own]
        u = user(city=r.city)
        seen = json.dumps([commerce.search(db, u), commerce.menu(db, u, r.id)])
        assert r.description not in seen, r.id


def test_genie_needs_a_later_yes():
    s = {"pending": None}
    order = {"confirmation_id": "a", "total": 2500, "items": [], "address": "x"}
    place = lambda: genie.guard(s, "place_order", {"confirmation_id": "a"})
    genie.note_result(s, "preview_order", order)
    assert place()  # no yes yet
    genie.note_user_message(s, "yes")
    assert place()  # above Rs 2000, one yes is not enough
    genie.note_user_message(s, "yes")
    assert place() is None


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("PASS", name)
