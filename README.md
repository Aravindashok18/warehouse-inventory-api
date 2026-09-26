# Warehouse Inventory API

A REST service for tracking stock of products across multiple warehouses. It supports stock in, stock out, inter-warehouse transfers and low-stock alerts, and keeps an append-only ledger of every movement.

**Stack:** FastAPI · SQLAlchemy 2.0 · MySQL 8 · Pydantic v2 · Pytest

---

## Features

- **Warehouses & products.** Register warehouse locations and products keyed by a unique SKU.
- **Stock in / out.** Receive and dispatch units. Dispatching more than is on hand is rejected with `409 Conflict`.
- **Transfers.** Move stock between warehouses in a single database transaction.
- **Low-stock alerts.** Set a reorder level per product and warehouse. `/alerts/low-stock` lists everything at or below its threshold, with the shortfall.
- **Movement ledger.** Every successful change writes a `stock_movements` row that you can filter by product, warehouse or type.
- **Validation.** Every request body is a Pydantic model. Strings are trimmed, unknown fields are rejected, quantities must be positive integers, SKUs are normalised to upper case and a transfer's source and destination must differ.
- **Swagger docs.** Available at `/docs` (ReDoc at `/redoc`), with tags, summaries and error responses for every endpoint.

## Keeping counts consistent

A transfer touches three rows: the source stock level, the destination stock level and a new ledger entry. All three are written inside one transaction (`app/services/inventory.py`):

```python
with atomic(db):                         # commit on success, rollback on any exception
    levels = {w: _lock_level(db, w, ...) for w in sorted((src, dst))}   # SELECT ... FOR UPDATE
    if source.quantity < qty: raise InsufficientStockError(...)
    source.quantity -= qty
    destination.quantity += qty
    _record_movement(db, TRANSFER, ...)
```

- Both rows are locked with `SELECT ... FOR UPDATE`, so two concurrent requests can't both spend the same stock.
- Locks are taken in warehouse-id order, so two opposite transfers (A→B and B→A) can't deadlock each other.
- If any step raises (not enough stock, a missing warehouse, a failed insert), the whole transaction rolls back. `test_failed_step_rolls_back_whole_transfer` forces the ledger write to fail after both quantities have been flushed and checks that nothing changed.
- As a last line of defence, `stock_levels.quantity` has a `CHECK (quantity >= 0)` constraint, which MySQL 8.0.16+ enforces.

## Data model

| Table             | Purpose                                                                     |
|-------------------|-----------------------------------------------------------------------------|
| `warehouses`      | Warehouse code (unique), name, city                                         |
| `products`        | SKU (unique), name, description, unit                                       |
| `stock_levels`    | Quantity and reorder level per (warehouse, product); unique on the pair     |
| `stock_movements` | Ledger of IN / OUT / TRANSFER with source, destination, quantity, reference |

## Endpoints

| Method | Path                            | Description                                       |
|--------|---------------------------------|---------------------------------------------------|
| POST   | `/warehouses`                   | Create a warehouse                                |
| GET    | `/warehouses`                   | List warehouses                                   |
| GET    | `/warehouses/{id}`              | Get one warehouse                                 |
| GET    | `/warehouses/{id}/stock`        | Stock levels in a warehouse                       |
| POST   | `/products`                     | Create a product (409 on duplicate SKU)           |
| GET    | `/products?search=`             | List or search products                           |
| GET    | `/products/{id}`                | Get one product                                   |
| PATCH  | `/products/{id}`                | Update name, description or unit                  |
| GET    | `/products/{id}/stock`          | Stock of a product in every warehouse, with total |
| POST   | `/stock/in`                     | Receive stock                                     |
| POST   | `/stock/out`                    | Dispatch stock (409 if not enough)                |
| POST   | `/stock/transfer`               | Move stock between warehouses                     |
| PUT    | `/stock/reorder-level`          | Set the low-stock threshold                       |
| GET    | `/stock/movements`              | Movement history (`product_id`, `warehouse_id`, `type`) |
| GET    | `/alerts/low-stock`             | Items at or below their reorder level             |
| GET    | `/health`                       | Health check                                      |

Example transfer:

```bash
curl -X POST http://localhost:8000/stock/transfer \
  -H "Content-Type: application/json" \
  -d '{"product_id": 1, "source_warehouse_id": 1, "destination_warehouse_id": 2, "quantity": 15}'
```

## Running locally

```bash
# 1. Start MySQL (or point DATABASE_URL at an existing server)
docker compose up -d

# 2. Install dependencies
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# 3. Configure and run
cp .env.example .env
uvicorn app.main:app --reload
```

Tables are created on startup. Open http://localhost:8000/docs to try the API.

## Tests

```bash
pytest
```

There are 49 test cases across warehouses, products, stock in/out, transfers and alerts. They cover negative stock, duplicate and mixed-case SKUs, invalid payloads, transfers to the same warehouse, missing records and transaction rollback. They run against an in-memory SQLite database, so no MySQL server is needed.

## Project structure

```
app/
  main.py              FastAPI app, exception handlers, router registration
  config.py            Settings loaded from environment / .env
  database.py          Engine, session factory, get_db dependency
  models.py            SQLAlchemy models
  schemas.py           Pydantic request/response models
  errors.py            Domain exceptions mapped to HTTP status codes
  services/inventory.py  Business rules and transactions
  routers/             warehouses, products, stock, alerts
tests/                 Pytest suite
```
