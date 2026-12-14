import json
import os
from typing import Literal

import httpx
from langchain_core.tools import tool

PRODUCTS_API_URL = os.getenv("PRODUCTS_API_URL", "http://localhost:3000").rstrip("/")
# The products API rejects requests without an `appcode` header.
APP_CODE = os.getenv("APP_CODE", "ilyn-bd-app")


def _availability(product: dict) -> str:
    """Spell availability out so the model doesn't have to interpret two booleans."""
    online = product.get("has_website_stock")
    store = product.get("has_store_stock")
    if online and store:
        return "in stock online and in store"
    if online:
        return "in stock online only"
    if store:
        return "in stock in store only"
    return "out of stock"


def _compact(product: dict) -> dict:
    """Keep only the fields the model needs, so small local models stay focused."""
    return {
        "id": product["id"],
        "title": (product.get("title") or "").strip(),
        "code": product.get("code"),
        "price": product.get("sell_price"),
        "currency": product.get("currency"),
        "discount_amount": product.get("discount_amount") or 0,
        "promotion": product.get("promotion"),
        "availability": _availability(product),
    }


# content_and_artifact: the tool returns (content, artifact).
# - content  -> compact JSON the model reads
# - artifact -> the full product rows, NOT sent to the model; /chat returns them to the client
@tool(response_format="content_and_artifact")
async def search_products(
    query: str,
    min_price: float | None = None,
    max_price: float | None = None,
    sort: Literal["relevance", "price_low_to_high", "price_high_to_low"] = "relevance",
    limit: int = 5,
    page: int = 1,
) -> tuple[str, dict | None]:
    """Search the product catalog.

    Matches product title and product code. Use a short keyword
    (e.g. "polo", "panjabi") or a product code (e.g. "267074K").

    Args:
        query: Search text, at least 2 characters.
        min_price: Only products priced at or above this amount (BDT).
        max_price: Only products priced at or below this amount (BDT).
        sort: "price_low_to_high" for cheapest first, "price_high_to_low" for
            most expensive first, otherwise "relevance".
        limit: Number of products to return (1-20).
        page: Page number, starting at 1. Use 2, 3, ... for more results.
    """
    params: dict = {
        "q": query,
        "limit": max(1, min(limit, 20)),
        "page": max(1, page),
    }
    if min_price is not None:
        params["min_price"] = min_price
    if max_price is not None:
        params["max_price"] = max_price
    if sort == "price_low_to_high":
        params["direction"] = "asc"
    elif sort == "price_high_to_low":
        params["direction"] = "desc"

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                f"{PRODUCTS_API_URL}/products",
                params=params,
                headers={"appcode": APP_CODE},
            )
    except httpx.HTTPError as error:
        return json.dumps({"error": f"Products API is unreachable: {error}"}), None

    try:
        body = response.json()
    except ValueError:
        body = {}
    message = body.get("message") or ""

    # The API answers "no matches" with a 400 and "Product not found!": treat it as empty.
    if response.status_code == 400 and "not found" in message.lower():
        empty = {"total": 0, "page": params["page"], "results": []}
        return json.dumps(empty), empty

    if response.status_code != 200 or not body.get("success"):
        error = message or f"Products API returned {response.status_code}"
        return json.dumps({"error": error}), None

    data = body.get("data") or {}
    rows = data.get("rows", [])
    total = data.get("count", len(rows))

    content = {
        "total": total,
        "page": params["page"],
        "results": [_compact(p) for p in rows],
    }
    artifact = {"total": total, "page": params["page"], "results": rows}
    return json.dumps(content, ensure_ascii=False), artifact


TOOLS = [search_products]
