from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ProductCreate, ProductOut, ProductStockOut, ProductUpdate, StockLevelOut
from app.services import inventory

router = APIRouter(prefix="/products", tags=["Products"])


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a product",
    responses={409: {"description": "SKU already exists"}},
)
def create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    return inventory.create_product(db, payload)


@router.get("", response_model=List[ProductOut], summary="List products")
def list_products(
    search: Optional[str] = Query(None, max_length=100, description="Match against SKU or name"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    return inventory.list_products(db, search, limit, offset)


@router.get(
    "/{product_id}",
    response_model=ProductOut,
    summary="Get a product",
    responses={404: {"description": "Product not found"}},
)
def get_product(product_id: int, db: Session = Depends(get_db)):
    return inventory.get_product(db, product_id)


@router.patch(
    "/{product_id}",
    response_model=ProductOut,
    summary="Update product details",
    description="SKU is immutable once created; only name, description and unit can change.",
    responses={404: {"description": "Product not found"}},
)
def update_product(product_id: int, payload: ProductUpdate, db: Session = Depends(get_db)):
    return inventory.update_product(db, product_id, payload)


@router.get(
    "/{product_id}/stock",
    response_model=ProductStockOut,
    summary="Stock of a product across all warehouses",
    responses={404: {"description": "Product not found"}},
)
def get_product_stock(product_id: int, db: Session = Depends(get_db)):
    product, levels = inventory.product_stock(db, product_id)
    return ProductStockOut(
        product=ProductOut.model_validate(product),
        total_quantity=sum(level.quantity for level in levels),
        levels=[StockLevelOut.from_level(level) for level in levels],
    )
