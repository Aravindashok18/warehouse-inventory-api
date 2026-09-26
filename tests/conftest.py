import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def client(session_factory):
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def make_warehouse(client):
    def _make(code="BLR-01", name="Bengaluru Central", city="Bengaluru"):
        response = client.post("/warehouses", json={"code": code, "name": name, "city": city})
        assert response.status_code == 201, response.text
        return response.json()

    return _make


@pytest.fixture()
def make_product(client):
    def _make(sku="KB-001", name="Mechanical Keyboard"):
        response = client.post("/products", json={"sku": sku, "name": name})
        assert response.status_code == 201, response.text
        return response.json()

    return _make


@pytest.fixture()
def stock_in(client):
    def _stock_in(warehouse_id, product_id, quantity):
        response = client.post(
            "/stock/in",
            json={"warehouse_id": warehouse_id, "product_id": product_id, "quantity": quantity},
        )
        assert response.status_code == 200, response.text
        return response.json()

    return _stock_in


@pytest.fixture()
def quantity_of(client):
    """Read the current quantity of a product in a warehouse (0 if never stocked)."""

    def _quantity(warehouse_id, product_id):
        levels = client.get(f"/warehouses/{warehouse_id}/stock").json()
        for level in levels:
            if level["product_id"] == product_id:
                return level["quantity"]
        return 0

    return _quantity
