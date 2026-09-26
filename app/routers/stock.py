from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MovementType
from app.schemas import (
    MovementOut,
    ReorderLevelUpdate,
    StockChange,
    StockChangeOut,
    StockLevelOut,
    TransferOut,
    TransferRequest,
)
from app.services import inventory

router = APIRouter(prefix="/stock", tags=["Stock"])

NOT_FOUND = {404: {"description": "Warehouse or product not found"}}


@router.post(
    "/in",
    response_model=StockChangeOut,
    summary="Receive stock into a warehouse",
    responses=NOT_FOUND,
)
def stock_in(payload: StockChange, db: Session = Depends(get_db)):
    level, movement = inventory.receive_stock(db, payload)
    return StockChangeOut(level=StockLevelOut.from_level(level), movement=MovementOut.model_validate(movement))


@router.post(
    "/out",
    response_model=StockChangeOut,
    summary="Dispatch stock from a warehouse",
    responses={**NOT_FOUND, 409: {"description": "Not enough stock"}},
)
def stock_out(payload: StockChange, db: Session = Depends(get_db)):
    level, movement = inventory.dispatch_stock(db, payload)
    return StockChangeOut(level=StockLevelOut.from_level(level), movement=MovementOut.model_validate(movement))


@router.post(
    "/transfer",
    response_model=TransferOut,
    summary="Move stock between two warehouses",
    description=(
        "Decrements the source, increments the destination and writes a ledger entry in a single "
        "database transaction. If any step fails, nothing is saved."
    ),
    responses={**NOT_FOUND, 409: {"description": "Not enough stock at the source warehouse"}},
)
def transfer(payload: TransferRequest, db: Session = Depends(get_db)):
    source, destination, movement = inventory.transfer_stock(db, payload)
    return TransferOut(
        source=StockLevelOut.from_level(source),
        destination=StockLevelOut.from_level(destination),
        movement=MovementOut.model_validate(movement),
    )


@router.put(
    "/reorder-level",
    response_model=StockLevelOut,
    summary="Set the low-stock threshold for a product in a warehouse",
    responses=NOT_FOUND,
)
def update_reorder_level(payload: ReorderLevelUpdate, db: Session = Depends(get_db)):
    return StockLevelOut.from_level(inventory.set_reorder_level(db, payload))


@router.get("/movements", response_model=List[MovementOut], summary="Stock movement history")
def movements(
    product_id: Optional[int] = Query(None, gt=0),
    warehouse_id: Optional[int] = Query(None, gt=0, description="Matches either side of a transfer"),
    movement_type: Optional[MovementType] = Query(None, alias="type"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    return inventory.list_movements(db, product_id, warehouse_id, movement_type, limit, offset)
