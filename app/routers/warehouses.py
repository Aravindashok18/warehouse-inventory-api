from typing import List

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import StockLevelOut, WarehouseCreate, WarehouseOut
from app.services import inventory

router = APIRouter(prefix="/warehouses", tags=["Warehouses"])


@router.post(
    "",
    response_model=WarehouseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a warehouse",
    responses={409: {"description": "Warehouse code already exists"}},
)
def create_warehouse(payload: WarehouseCreate, db: Session = Depends(get_db)):
    return inventory.create_warehouse(db, payload)


@router.get("", response_model=List[WarehouseOut], summary="List warehouses")
def list_warehouses(db: Session = Depends(get_db)):
    return inventory.list_warehouses(db)


@router.get(
    "/{warehouse_id}",
    response_model=WarehouseOut,
    summary="Get a warehouse",
    responses={404: {"description": "Warehouse not found"}},
)
def get_warehouse(warehouse_id: int, db: Session = Depends(get_db)):
    return inventory.get_warehouse(db, warehouse_id)


@router.get(
    "/{warehouse_id}/stock",
    response_model=List[StockLevelOut],
    summary="Stock held in a warehouse",
    responses={404: {"description": "Warehouse not found"}},
)
def get_warehouse_stock(warehouse_id: int, db: Session = Depends(get_db)):
    return [StockLevelOut.from_level(level) for level in inventory.warehouse_stock(db, warehouse_id)]
