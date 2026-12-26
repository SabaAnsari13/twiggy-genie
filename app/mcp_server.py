"""The 8 MCP tools. Thin wrappers: every rule stays in commerce.py."""
from contextlib import asynccontextmanager

from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel

from app import commerce
from app.auth import user_for_token
from app.db import SessionLocal


# These classes become the output schemas that MCP clients see
class Dish(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int | None = None
    blocked_because: str | None = None


class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    dishes: list[Dish]


class Menu(BaseModel):
    restaurant_id: str
    name: str
    open_now: bool
    dishes: list[Dish]


class Line(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    restaurant: str | None = None
    eta_minutes: int | None = None


class Preview(Cart):
    confirmation_id: str
    address: str | None
    over_budget: bool
    needs_high_value_confirmation: bool


class Order(BaseModel):
    order_id: int
    status: str
    items: list[Line]
    total: int


mcp = FastMCP(
    "twiggy", stateless_http=True, json_response=True,
    # Off so the Render hostname is accepted; every request still needs a token
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def token_of(headers) -> str:
    scheme, _, token = headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


def run(ctx: Context, action, *args):
    """Open a database session, find the user from the token, apply one rule function."""
    with SessionLocal() as db:
        user = user_for_token(db, token_of(ctx.request_context.request.headers))
        return action(db, user, *args)


@mcp.tool()
def search_restaurants(ctx: Context, query: str | None = None, cuisine: str | None = None,
                       veg_only: bool = False, max_price: int | None = None,
                       min_rating: float | None = None, max_eta: int | None = None,
                       min_spice: int | None = None) -> list[Restaurant]:
    """Search open restaurants. query is ONE dish name or restaurant name, not both. Use get_menu for a full menu. Results already respect the user's diet and allergens."""
    return run(ctx, commerce.search, query, cuisine, veg_only, max_price, min_rating, max_eta, min_spice)


@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> Menu:
    """Get a restaurant's menu. Dishes with blocked_because cannot be ordered."""
    return run(ctx, commerce.menu, restaurant_id)


@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> Cart:
    """SET the quantity of a dish in the cart. 0 removes it."""
    return run(ctx, commerce.set_item, dish_id, quantity)


@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Show the cart."""
    return run(ctx, commerce.view_cart)


@mcp.tool()
def preview_order(ctx: Context) -> Preview:
    """Preview the order and get a confirmation id. Show it to the user and wait for yes."""
    return run(ctx, commerce.preview)


@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, confirm_high_value: bool = False) -> Order:
    """Place a previewed order. Only after the user says yes. Above Rs 2000, ask again."""
    return run(ctx, commerce.place, confirmation_id, confirm_high_value)


@mcp.tool()
def track_order(ctx: Context, order_id: int) -> Order:
    """Get an order's status."""
    return run(ctx, commerce.track, order_id)


@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> Order:
    """Cancel an order that is still PLACED or ACCEPTED."""
    return run(ctx, commerce.cancel, order_id)


def known_token(token: str) -> bool:
    with SessionLocal() as db:
        return user_for_token(db, token) is not None


def register(app):
    app.router.routes.extend(mcp.streamable_http_app().routes)  # adds /mcp

    @asynccontextmanager
    async def lifespan(_):
        async with mcp.session_manager.run():
            yield

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def require_token(request, call_next):
        if request.url.path.startswith("/mcp"):
            if not await run_in_threadpool(known_token, token_of(request.headers)):
                return JSONResponse({"detail": "Missing or invalid token"}, status_code=401)
        return await call_next(request)
