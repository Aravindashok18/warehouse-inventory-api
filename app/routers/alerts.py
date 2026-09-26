from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import LowStockAlert
from app.services import inventory

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get(
    "/low-stock",
    response_model=List[LowStockAlert],
    summary="Products at or below their reorder level",
    responses={404: {"description": "Warehouse not found"}},
)
def low_stock(
    warehouse_id: Optional[int] = Query(None, gt=0, description="Only show alerts for this warehouse"),
    db: Session = Depends(get_db),
):
    return [LowStockAlert.from_level(level) for level in inventory.low_stock_levels(db, warehouse_id)]
