"""All ordering rules live here, so REST, MCP and Genie share them."""
import math
import os
import secrets
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import delete, select

from app.models import CartItem, Dish, Order, Preview, Restaurant, User

IST = timezone(timedelta(hours=5, minutes=30))
HIGH_VALUE = 2000


class RuleError(Exception):
    """A request that breaks a rule. The message is safe to show the user."""


def now():
    return datetime.now(timezone.utc)


def is_open(r):
    fake = os.getenv("TEST_TIME")  # e.g. 13:00, for night testing only
    t = time.fromisoformat(fake) if fake else now().astimezone(IST).time()
    if r.opens <= r.closes:
        in_hours = r.opens <= t < r.closes
    else:  # crosses midnight, e.g. 18:00-02:00
        in_hours = t >= r.opens or t < r.closes
    return r.is_open and in_hours


def distance_km(user, r):  # haversine formula
    lat1, lat2 = math.radians(user.lat), math.radians(r.lat)
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(r.lng - user.lng) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def eta(user, r, prep_minutes):
    return prep_minutes + math.ceil(distance_km(user, r) * 3)  # 3 min per km


def problem(user, dish):
    """Why this user must not get this dish, or None if it is fine."""
    bad = set(dish.allergens) & set(user.allergens)
    if bad:
        return f"contains {', '.join(sorted(bad))}"
    ok = {"veg": dish.veg_type == "veg",
          "jain": dish.veg_type == "veg" and dish.jain_friendly,
          "eggetarian": dish.veg_type in ("veg", "egg"),
          "nonveg": True}[user.diet]
    return None if ok else f"not allowed on a {user.diet} diet"


def dish_info(d):
    return {"dish_id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
            "spice_level": d.spice_level, "allergens": d.allergens, "rating": d.rating}


def search(db, user, query=None, cuisine=None, veg_only=False, max_price=None,
           min_rating=None, max_eta=None, min_spice=None, limit=5):
    rows = db.execute(select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)
                      .where(Restaurant.city == user.city).order_by(Dish.rating.desc())).all()
    found = {}
    for d, r in rows:
        minutes = eta(user, r, d.prep_minutes)
        if (not is_open(r) or problem(user, d)
                or (query and query.lower() not in d.name.lower() and query.lower() not in r.name.lower())
                or (cuisine and cuisine.lower() != r.cuisine.lower())
                or (veg_only and d.veg_type != "veg")
                or (max_price is not None and d.price > max_price)
                or (min_rating is not None and r.rating < min_rating)
                or (max_eta is not None and minutes > max_eta)
                or (min_spice is not None and d.spice_level < min_spice)):
            continue
        # The description is left out on purpose: it is untrusted text
        entry = found.setdefault(r.id, {"restaurant_id": r.id, "name": r.name,
                                        "cuisine": r.cuisine, "rating": r.rating, "dishes": []})
        if len(entry["dishes"]) < 5:
            entry["dishes"].append(dish_info(d) | {"eta_minutes": minutes})
    return sorted(found.values(), key=lambda e: -e["rating"])[:limit]


def menu(db, user, restaurant_id):
    r = db.get(Restaurant, restaurant_id)
    if not r or r.city != user.city:
        raise RuleError("Restaurant not found in your city")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id)).all()
    return {"restaurant_id": r.id, "name": r.name, "open_now": is_open(r),
            "dishes": [dish_info(d) | {"blocked_because": problem(user, d)} for d in dishes]}


def lock_user(db, user):
    # One cart or order change at a time per user, so they cannot race
    db.execute(select(User.id).where(User.id == user.id).with_for_update())


def cart_rows(db, user):
    return db.execute(select(CartItem, Dish).join(Dish, CartItem.dish_id == Dish.id)
                      .where(CartItem.user_id == user.id).order_by(Dish.id)).all()


def view_cart(db, user):
    rows = cart_rows(db, user)
    items = [{"dish_id": d.id, "name": d.name, "price": d.price, "quantity": c.quantity}
             for c, d in rows]
    result = {"items": items, "total": sum(i["price"] * i["quantity"] for i in items)}
    if rows:
        r = db.get(Restaurant, rows[0][1].restaurant_id)
        result |= {"restaurant": r.name, "eta_minutes": eta(user, r, max(d.prep_minutes for _, d in rows))}
    return result


def set_item(db, user, dish_id, quantity):
    """Set how many of a dish are in the cart. 0 removes it."""
    lock_user(db, user)
    if not 0 <= quantity <= 20:
        raise RuleError("Quantity must be between 0 and 20")
    item = db.get(CartItem, (user.id, dish_id))
    if quantity == 0:
        if item:
            db.delete(item)
    else:
        d = db.get(Dish, dish_id)
        r = d and db.get(Restaurant, d.restaurant_id)
        if not r or r.city != user.city:
            raise RuleError("Dish not found in your city")
        if not is_open(r):
            raise RuleError(f"{r.name} is closed")
        if why := problem(user, d):
            raise RuleError(f"{d.name} {why}")
        if any(other.restaurant_id != r.id for _, other in cart_rows(db, user)):
            raise RuleError("The cart has another restaurant's dishes. Remove them first.")
        if item:
            item.quantity = quantity
        else:
            db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    db.commit()
    return view_cart(db, user)


def checked_cart(db, user):
    rows = cart_rows(db, user)
    if not rows:
        raise RuleError("Your cart is empty")
    for _, d in rows:  # check again: the profile or the time may have changed
        if why := problem(user, d):
            raise RuleError(f"{d.name} {why}")
        if not is_open(db.get(Restaurant, d.restaurant_id)):
            raise RuleError("The restaurant is closed")
    cart = view_cart(db, user)
    return {"items": cart["items"], "total": cart["total"], "address": user.address}, cart


def preview(db, user):
    snapshot, cart = checked_cart(db, user)
    row = Preview(id=secrets.token_urlsafe(12), user_id=user.id, snapshot=snapshot,
                  expires_at=now() + timedelta(minutes=10))
    db.add(row)
    db.commit()
    return cart | {"confirmation_id": row.id, "address": user.address,
                   "over_budget": cart["total"] > user.budget,
                   "needs_high_value_confirmation": cart["total"] > HIGH_VALUE}


def place(db, user, confirmation_id, confirm_high_value=False):
    lock_user(db, user)
    p = db.get(Preview, confirmation_id)
    if not p or p.user_id != user.id or p.used_at or p.expires_at < now():
        raise RuleError("Invalid, used or expired confirmation id. Preview again.")
    snapshot, _ = checked_cart(db, user)
    if snapshot != p.snapshot:
        raise RuleError("The cart changed after the preview. Preview again.")
    if snapshot["total"] > HIGH_VALUE and not confirm_high_value:
        raise RuleError(f"Total is above Rs {HIGH_VALUE}. Ask the user to confirm again.")
    order = Order(user_id=user.id, preview_id=p.id, items=snapshot["items"], total=snapshot["total"])
    db.add(order)
    p.used_at = now()
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return track(db, user, order.id)


def status(order):  # simulator: the status depends only on elapsed time
    if order.cancelled_at:
        return "CANCELLED"
    minutes = (now() - order.placed_at).total_seconds() / 60
    for limit, name in [(1, "PLACED"), (2, "ACCEPTED"), (5, "PREPARING"), (10, "OUT_FOR_DELIVERY")]:
        if minutes < limit:
            return name
    return "DELIVERED"


def own_order(db, user, order_id):
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise RuleError("Order not found")
    return order


def track(db, user, order_id):
    o = own_order(db, user, order_id)
    return {"order_id": o.id, "status": status(o), "items": o.items, "total": o.total}


def cancel(db, user, order_id):
    lock_user(db, user)
    order = own_order(db, user, order_id)
    if status(order) not in ("PLACED", "ACCEPTED"):
        raise RuleError("Too late to cancel")
    order.cancelled_at = now()
    db.commit()
    return track(db, user, order_id)
