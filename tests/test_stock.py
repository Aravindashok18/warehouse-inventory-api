import pytest
from sqlalchemy.exc import IntegrityError

from app.models import StockLevel


@pytest.fixture()
def setup(make_warehouse, make_product):
    return make_warehouse(), make_product()


def test_stock_in_creates_level(client, setup):
    warehouse, product = setup
    response = client.post(
        "/stock/in",
        json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 25, "reference": "PO-1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["level"]["quantity"] == 25
    assert body["movement"]["movement_type"] == "IN"
    assert body["movement"]["destination_warehouse_id"] == warehouse["id"]


def test_stock_in_accumulates(setup, stock_in, quantity_of):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 10)
    stock_in(warehouse["id"], product["id"], 15)
    assert quantity_of(warehouse["id"], product["id"]) == 25


@pytest.mark.parametrize("quantity", [0, -5])
def test_stock_in_rejects_non_positive_quantity(client, setup, quantity):
    warehouse, product = setup
    response = client.post(
        "/stock/in", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": quantity}
    )
    assert response.status_code == 422


def test_stock_in_rejects_fractional_quantity(client, setup):
    warehouse, product = setup
    response = client.post(
        "/stock/in", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 2.5}
    )
    assert response.status_code == 422


def test_stock_in_unknown_warehouse(client, make_product):
    product = make_product()
    response = client.post("/stock/in", json={"warehouse_id": 99, "product_id": product["id"], "quantity": 5})
    assert response.status_code == 404


def test_stock_in_unknown_product(client, make_warehouse):
    warehouse = make_warehouse()
    response = client.post("/stock/in", json={"warehouse_id": warehouse["id"], "product_id": 99, "quantity": 5})
    assert response.status_code == 404


def test_stock_out_reduces_quantity(client, setup, stock_in):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 20)
    response = client.post(
        "/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 8}
    )
    assert response.status_code == 200
    assert response.json()["level"]["quantity"] == 12
    assert response.json()["movement"]["movement_type"] == "OUT"


def test_stock_out_to_exactly_zero(client, setup, stock_in, quantity_of):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 5)
    response = client.post(
        "/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 5}
    )
    assert response.status_code == 200
    assert quantity_of(warehouse["id"], product["id"]) == 0


def test_stock_out_cannot_go_negative(client, setup, stock_in, quantity_of):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 3)
    response = client.post(
        "/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 4}
    )
    assert response.status_code == 409
    assert "only 3 in stock" in response.json()["detail"]
    assert quantity_of(warehouse["id"], product["id"]) == 3


def test_stock_out_with_no_stock_record(client, setup):
    warehouse, product = setup
    response = client.post(
        "/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 1}
    )
    assert response.status_code == 409


def test_failed_stock_out_writes_no_movement(client, setup, stock_in):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 2)
    client.post("/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 10})
    movements = client.get("/stock/movements", params={"product_id": product["id"]}).json()
    assert [m["movement_type"] for m in movements] == ["IN"]


def test_database_rejects_negative_quantity(session_factory, setup):
    warehouse, product = setup
    session = session_factory()
    session.add(StockLevel(warehouse_id=warehouse["id"], product_id=product["id"], quantity=-1, reorder_level=0))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.close()


def test_movement_history_filters(client, make_warehouse, make_product, stock_in):
    blr = make_warehouse(code="BLR-01")
    mum = make_warehouse(code="MUM-01", name="Mumbai")
    product = make_product()
    stock_in(blr["id"], product["id"], 10)
    stock_in(mum["id"], product["id"], 10)
    client.post("/stock/out", json={"warehouse_id": blr["id"], "product_id": product["id"], "quantity": 1})

    blr_moves = client.get("/stock/movements", params={"warehouse_id": blr["id"]}).json()
    assert [m["movement_type"] for m in blr_moves] == ["OUT", "IN"]

    outs = client.get("/stock/movements", params={"type": "OUT"}).json()
    assert len(outs) == 1


def test_set_reorder_level(client, setup, stock_in):
    warehouse, product = setup
    stock_in(warehouse["id"], product["id"], 50)
    response = client.put(
        "/stock/reorder-level",
        json={"warehouse_id": warehouse["id"], "product_id": product["id"], "reorder_level": 60},
    )
    assert response.status_code == 200
    assert response.json()["reorder_level"] == 60
    assert response.json()["is_low"] is True


def test_reorder_level_cannot_be_negative(client, setup):
    warehouse, product = setup
    response = client.put(
        "/stock/reorder-level",
        json={"warehouse_id": warehouse["id"], "product_id": product["id"], "reorder_level": -1},
    )
    assert response.status_code == 422
