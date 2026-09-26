"""Business rules for stock movements.

Every function that changes quantities runs inside ``atomic()`` so the stock
level update and its ledger entry are committed together or not at all.
"""
from contextlib import contextmanager
from typing import Iterator, List, Optional, Tuple

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.errors import ConflictError, InsufficientStockError, NotFoundError
from app.models import MovementType, Product, StockLevel, StockMovement, Warehouse
from app.schemas import (
    ProductCreate,
    ProductUpdate,
    ReorderLevelUpdate,
    StockChange,
    TransferRequest,
    WarehouseCreate,
)


@contextmanager
def atomic(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


# --- Lookups ----------------------------------------------------------------


def get_warehouse(db: Session, warehouse_id: int) -> Warehouse:
    warehouse = db.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise NotFoundError(f"Warehouse {warehouse_id} not found")
    return warehouse


def get_product(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise NotFoundError(f"Product {product_id} not found")
    return product


def _lock_level(
    db: Session, warehouse_id: int, product_id: int, create: bool = False
) -> Optional[StockLevel]:
    """Fetch a stock row with SELECT ... FOR UPDATE, optionally creating it."""
    stmt = (
        select(StockLevel)
        .where(StockLevel.warehouse_id == warehouse_id, StockLevel.product_id == product_id)
        .with_for_update()
    )
    level = db.scalars(stmt).one_or_none()
    if level is None and create:
        level = StockLevel(warehouse_id=warehouse_id, product_id=product_id, quantity=0, reorder_level=10)
        db.add(level)
        db.flush()
    return level


def _record_movement(
    db: Session,
    movement_type: MovementType,
    product_id: int,
    quantity: int,
    source_warehouse_id: Optional[int] = None,
    destination_warehouse_id: Optional[int] = None,
    reference: Optional[str] = None,
) -> StockMovement:
    movement = StockMovement(
        movement_type=movement_type,
        product_id=product_id,
        quantity=quantity,
        source_warehouse_id=source_warehouse_id,
        destination_warehouse_id=destination_warehouse_id,
        reference=reference,
    )
    db.add(movement)
    db.flush()
    return movement


# --- Warehouses & products --------------------------------------------------


def create_warehouse(db: Session, data: WarehouseCreate) -> Warehouse:
    if db.scalar(select(Warehouse.id).where(Warehouse.code == data.code)) is not None:
        raise ConflictError(f"Warehouse code '{data.code}' already exists")
    warehouse = Warehouse(**data.model_dump())
    try:
        with atomic(db):
            db.add(warehouse)
    except IntegrityError:
        raise ConflictError(f"Warehouse code '{data.code}' already exists")
    return warehouse


def list_warehouses(db: Session) -> List[Warehouse]:
    return list(db.scalars(select(Warehouse).order_by(Warehouse.code)))


def warehouse_stock(db: Session, warehouse_id: int) -> List[StockLevel]:
    get_warehouse(db, warehouse_id)
    stmt = (
        select(StockLevel)
        .options(joinedload(StockLevel.product), joinedload(StockLevel.warehouse))
        .where(StockLevel.warehouse_id == warehouse_id)
        .order_by(StockLevel.product_id)
    )
    return list(db.scalars(stmt))


def create_product(db: Session, data: ProductCreate) -> Product:
    if db.scalar(select(Product.id).where(Product.sku == data.sku)) is not None:
        raise ConflictError(f"SKU '{data.sku}' already exists")
    product = Product(**data.model_dump())
    try:
        with atomic(db):
            db.add(product)
    except IntegrityError:
        # Two requests raced past the check above; the unique index caught it.
        raise ConflictError(f"SKU '{data.sku}' already exists")
    return product


def list_products(db: Session, search: Optional[str], limit: int, offset: int) -> List[Product]:
    stmt = select(Product).order_by(Product.sku).limit(limit).offset(offset)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.sku.ilike(pattern), Product.name.ilike(pattern)))
    return list(db.scalars(stmt))


def update_product(db: Session, product_id: int, data: ProductUpdate) -> Product:
    product = get_product(db, product_id)
    with atomic(db):
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(product, field, value)
    return product


def product_stock(db: Session, product_id: int) -> Tuple[Product, List[StockLevel]]:
    product = get_product(db, product_id)
    stmt = (
        select(StockLevel)
        .options(joinedload(StockLevel.warehouse), joinedload(StockLevel.product))
        .where(StockLevel.product_id == product_id)
        .order_by(StockLevel.warehouse_id)
    )
    return product, list(db.scalars(stmt))


# --- Stock movements --------------------------------------------------------


def receive_stock(db: Session, data: StockChange) -> Tuple[StockLevel, StockMovement]:
    with atomic(db):
        get_warehouse(db, data.warehouse_id)
        get_product(db, data.product_id)
        level = _lock_level(db, data.warehouse_id, data.product_id, create=True)
        level.quantity += data.quantity
        movement = _record_movement(
            db,
            MovementType.IN,
            data.product_id,
            data.quantity,
            destination_warehouse_id=data.warehouse_id,
            reference=data.reference,
        )
    return level, movement


def dispatch_stock(db: Session, data: StockChange) -> Tuple[StockLevel, StockMovement]:
    with atomic(db):
        get_warehouse(db, data.warehouse_id)
        get_product(db, data.product_id)
        level = _lock_level(db, data.warehouse_id, data.product_id)
        available = level.quantity if level else 0
        if available < data.quantity:
            raise InsufficientStockError(
                f"Cannot remove {data.quantity} units: only {available} in stock "
                f"for product {data.product_id} at warehouse {data.warehouse_id}"
            )
        level.quantity -= data.quantity
        movement = _record_movement(
            db,
            MovementType.OUT,
            data.product_id,
            data.quantity,
            source_warehouse_id=data.warehouse_id,
            reference=data.reference,
        )
    return level, movement


def transfer_stock(db: Session, data: TransferRequest) -> Tuple[StockLevel, StockLevel, StockMovement]:
    src, dst = data.source_warehouse_id, data.destination_warehouse_id
    with atomic(db):
        get_product(db, data.product_id)
        get_warehouse(db, src)
        get_warehouse(db, dst)

        # Lock both rows in id order so two opposite transfers can't deadlock.
        levels = {}
        for warehouse_id in sorted((src, dst)):
            levels[warehouse_id] = _lock_level(db, warehouse_id, data.product_id, create=warehouse_id == dst)
        source, destination = levels[src], levels[dst]

        available = source.quantity if source else 0
        if available < data.quantity:
            raise InsufficientStockError(
                f"Cannot transfer {data.quantity} units: only {available} in stock "
                f"for product {data.product_id} at warehouse {src}"
            )

        source.quantity -= data.quantity
        db.flush()
        destination.quantity += data.quantity
        db.flush()

        movement = _record_movement(
            db,
            MovementType.TRANSFER,
            data.product_id,
            data.quantity,
            source_warehouse_id=src,
            destination_warehouse_id=dst,
            reference=data.reference,
        )
    return source, destination, movement


def set_reorder_level(db: Session, data: ReorderLevelUpdate) -> StockLevel:
    with atomic(db):
        get_warehouse(db, data.warehouse_id)
        get_product(db, data.product_id)
        level = _lock_level(db, data.warehouse_id, data.product_id, create=True)
        level.reorder_level = data.reorder_level
    return level


def list_movements(
    db: Session,
    product_id: Optional[int],
    warehouse_id: Optional[int],
    movement_type: Optional[MovementType],
    limit: int,
    offset: int,
) -> List[StockMovement]:
    stmt = select(StockMovement).order_by(StockMovement.id.desc()).limit(limit).offset(offset)
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if warehouse_id is not None:
        stmt = stmt.where(
            or_(
                StockMovement.source_warehouse_id == warehouse_id,
                StockMovement.destination_warehouse_id == warehouse_id,
            )
        )
    if movement_type is not None:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    return list(db.scalars(stmt))


def low_stock_levels(db: Session, warehouse_id: Optional[int] = None) -> List[StockLevel]:
    stmt = (
        select(StockLevel)
        .options(joinedload(StockLevel.warehouse), joinedload(StockLevel.product))
        .where(StockLevel.quantity <= StockLevel.reorder_level)
        .order_by(StockLevel.warehouse_id, StockLevel.product_id)
    )
    if warehouse_id is not None:
        get_warehouse(db, warehouse_id)
        stmt = stmt.where(StockLevel.warehouse_id == warehouse_id)
    return list(db.scalars(stmt))
