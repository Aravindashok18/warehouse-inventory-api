from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import Base, engine
from app.errors import InventoryError, inventory_error_handler
from app.routers import alerts, products, stock, warehouses

DESCRIPTION = """
Track stock of products across multiple warehouses.

* **Warehouses / Products** – register locations and SKUs
* **Stock** – receive, dispatch and transfer units; every change is written to a movement ledger
* **Alerts** – list products that have fallen to or below their reorder level
"""

TAGS = [
    {"name": "Warehouses", "description": "Warehouse locations"},
    {"name": "Products", "description": "Product catalogue keyed by SKU"},
    {"name": "Stock", "description": "Stock in / out, transfers and movement history"},
    {"name": "Alerts", "description": "Low-stock alerts"},
    {"name": "Health", "description": "Service health"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Warehouse Inventory API",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    lifespan=lifespan,
)

app.add_exception_handler(InventoryError, inventory_error_handler)

app.include_router(warehouses.router)
app.include_router(products.router)
app.include_router(stock.router)
app.include_router(alerts.router)


@app.get("/health", tags=["Health"], summary="Health check")
def health():
    return {"status": "ok"}
