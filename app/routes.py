from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import commerce
from app.auth import current_user, get_db

router = APIRouter(prefix="/api")


class CartChange(BaseModel):
    dish_id: str
    quantity: int


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


@router.get("/search")
def search(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
           max_price: int | None = None, min_rating: float | None = None,
           max_eta: int | None = None, min_spice: int | None = None,
           user=Depends(current_user), db=Depends(get_db)):
    return commerce.search(db, user, query, cuisine, veg_only, max_price, min_rating, max_eta, min_spice)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user=Depends(current_user), db=Depends(get_db)):
    return commerce.menu(db, user, restaurant_id)


@router.get("/cart")
def cart(user=Depends(current_user), db=Depends(get_db)):
    return commerce.view_cart(db, user)


@router.put("/cart")
def change_cart(body: CartChange, user=Depends(current_user), db=Depends(get_db)):
    return commerce.set_item(db, user, body.dish_id, body.quantity)


@router.post("/orders/preview")
def preview(user=Depends(current_user), db=Depends(get_db)):
    return commerce.preview(db, user)


@router.post("/orders")
def place(body: PlaceOrder, user=Depends(current_user), db=Depends(get_db)):
    return commerce.place(db, user, body.confirmation_id, body.confirm_high_value)


@router.get("/orders/{order_id}")
def track(order_id: int, user=Depends(current_user), db=Depends(get_db)):
    return commerce.track(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user=Depends(current_user), db=Depends(get_db)):
    return commerce.cancel(db, user, order_id)


def rule_error(request: Request, error: commerce.RuleError):
    return JSONResponse({"detail": str(error)}, status_code=400)


def register(app):
    app.include_router(router)
    app.add_exception_handler(commerce.RuleError, rule_error)
