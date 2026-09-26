import pytest

from app.services import inventory


@pytest.fixture()
def two_warehouses(make_warehouse, make_product, stock_in):
    blr = make_warehouse(code="BLR-01")
    mum = make_warehouse(code="MUM-01", name="Mumbai")
    product = make_product()
    stock_in(blr["id"], product["id"], 40)
    return blr, mum, product


def transfer(client, product, source, destination, quantity):
    return client.post(
        "/stock/transfer",
        json={
            "product_id": product["id"],
            "source_warehouse_id": source["id"],
            "destination_warehouse_id": destination["id"],
            "quantity": quantity,
        },
    )


def test_transfer_moves_stock(client, two_warehouses, quantity_of):
    blr, mum, product = two_warehouses
    response = transfer(client, product, blr, mum, 15)
    assert response.status_code == 200
    body = response.json()
    assert body["source"]["quantity"] == 25
    assert body["destination"]["quantity"] == 15
    assert quantity_of(blr["id"], product["id"]) == 25
    assert quantity_of(mum["id"], product["id"]) == 15


def test_transfer_records_single_movement(client, two_warehouses):
    blr, mum, product = two_warehouses
    transfer(client, product, blr, mum, 5)
    moves = client.get("/stock/movements", params={"type": "TRANSFER"}).json()
    assert len(moves) == 1
    assert moves[0]["source_warehouse_id"] == blr["id"]
    assert moves[0]["destination_warehouse_id"] == mum["id"]


def test_transfer_to_same_warehouse_is_invalid(client, two_warehouses):
    blr, _, product = two_warehouses
    response = transfer(client, product, blr, blr, 5)
    assert response.status_code == 422


def test_transfer_more_than_available(client, two_warehouses, quantity_of):
    blr, mum, product = two_warehouses
    response = transfer(client, product, blr, mum, 41)
    assert response.status_code == 409
    assert quantity_of(blr["id"], product["id"]) == 40
    assert quantity_of(mum["id"], product["id"]) == 0
    # The destination row created during the attempt must be rolled back too.
    assert client.get(f"/warehouses/{mum['id']}/stock").json() == []


def test_transfer_to_unknown_warehouse(client, two_warehouses, quantity_of):
    blr, _, product = two_warehouses
    response = transfer(client, product, blr, {"id": 999}, 5)
    assert response.status_code == 404
    assert quantity_of(blr["id"], product["id"]) == 40


def test_transfer_back_and_forth(client, two_warehouses, quantity_of):
    blr, mum, product = two_warehouses
    transfer(client, product, blr, mum, 30)
    transfer(client, product, mum, blr, 10)
    assert quantity_of(blr["id"], product["id"]) == 20
    assert quantity_of(mum["id"], product["id"]) == 20


def test_failed_step_rolls_back_whole_transfer(client, two_warehouses, quantity_of, monkeypatch):
    """If writing the ledger entry fails after both quantities changed, nothing is kept."""
    blr, mum, product = two_warehouses

    def broken_ledger(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(inventory, "_record_movement", broken_ledger)

    with pytest.raises(RuntimeError):
        transfer(client, product, blr, mum, 10)

    monkeypatch.undo()
    assert quantity_of(blr["id"], product["id"]) == 40
    assert quantity_of(mum["id"], product["id"]) == 0
    assert client.get("/stock/movements", params={"type": "TRANSFER"}).json() == []
