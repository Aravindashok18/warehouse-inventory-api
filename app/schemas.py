from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import MovementType, StockLevel


class RequestModel(BaseModel):
    """Base for request bodies: trims strings and rejects unknown fields."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


def _upper(value):
    return value.strip().upper() if isinstance(value, str) else value


# --- Warehouses -------------------------------------------------------------


class WarehouseCreate(RequestModel):
    code: str = Field(..., min_length=2, max_length=20, pattern=r"^[A-Z0-9-]+$", examples=["BLR-01"])
    name: str = Field(..., min_length=2, max_length=120, examples=["Bengaluru Central"])
    city: Optional[str] = Field(None, max_length=80, examples=["Bengaluru"])

    @field_validator("code", mode="before")
    @classmethod
    def normalise_code(cls, value):
        return _upper(value)


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    city: Optional[str]
    created_at: datetime


# --- Products ---------------------------------------------------------------


class ProductCreate(RequestModel):
    sku: str = Field(
        ...,
        min_length=3,
        max_length=40,
        pattern=r"^[A-Z0-9][A-Z0-9-]*$",
        description="Stock keeping unit. Stored upper-case, so `abc-1` and `ABC-1` are the same SKU.",
        examples=["KB-MECH-001"],
    )
    name: str = Field(..., min_length=2, max_length=150, examples=["Mechanical Keyboard"])
    description: Optional[str] = Field(None, max_length=2000)
    unit: str = Field("pcs", min_length=1, max_length=20)

    @field_validator("sku", mode="before")
    @classmethod
    def normalise_sku(cls, value):
        return _upper(value)


class ProductUpdate(RequestModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=2000)
    unit: Optional[str] = Field(None, min_length=1, max_length=20)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    description: Optional[str]
    unit: str
    created_at: datetime


# --- Stock ------------------------------------------------------------------


class StockChange(RequestModel):
    warehouse_id: int = Field(..., gt=0)
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0, le=1_000_000, description="Units to add or remove. Must be positive.")
    reference: Optional[str] = Field(None, max_length=64, examples=["PO-2024-0113"])


class TransferRequest(RequestModel):
    product_id: int = Field(..., gt=0)
    source_warehouse_id: int = Field(..., gt=0)
    destination_warehouse_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0, le=1_000_000)
    reference: Optional[str] = Field(None, max_length=64)

    @model_validator(mode="after")
    def check_different_warehouses(self):
        if self.source_warehouse_id == self.destination_warehouse_id:
            raise ValueError("source and destination warehouse must be different")
        return self


class ReorderLevelUpdate(RequestModel):
    warehouse_id: int = Field(..., gt=0)
    product_id: int = Field(..., gt=0)
    reorder_level: int = Field(..., ge=0, le=1_000_000)


class StockLevelOut(BaseModel):
    warehouse_id: int
    warehouse_code: str
    product_id: int
    sku: str
    product_name: str
    quantity: int
    reorder_level: int
    is_low: bool

    @classmethod
    def from_level(cls, level: StockLevel) -> "StockLevelOut":
        return cls(
            warehouse_id=level.warehouse_id,
            warehouse_code=level.warehouse.code,
            product_id=level.product_id,
            sku=level.product.sku,
            product_name=level.product.name,
            quantity=level.quantity,
            reorder_level=level.reorder_level,
            is_low=level.is_low,
        )


class ProductStockOut(BaseModel):
    product: ProductOut
    total_quantity: int
    levels: List[StockLevelOut]


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    movement_type: MovementType
    quantity: int
    source_warehouse_id: Optional[int]
    destination_warehouse_id: Optional[int]
    reference: Optional[str]
    created_at: datetime


class StockChangeOut(BaseModel):
    level: StockLevelOut
    movement: MovementOut


class TransferOut(BaseModel):
    source: StockLevelOut
    destination: StockLevelOut
    movement: MovementOut


class LowStockAlert(StockLevelOut):
    shortfall: int = Field(..., description="Units needed to get back up to the reorder level.")

    @classmethod
    def from_level(cls, level: StockLevel) -> "LowStockAlert":
        base = StockLevelOut.from_level(level).model_dump()
        return cls(**base, shortfall=max(level.reorder_level - level.quantity, 0))
