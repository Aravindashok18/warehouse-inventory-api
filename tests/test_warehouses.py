def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_warehouse(client):
    response = client.post("/warehouses", json={"code": "blr-01", "name": "Bengaluru Central", "city": "Bengaluru"})
    assert response.status_code == 201
    body = response.json()
    assert body["code"] == "BLR-01"
    assert body["name"] == "Bengaluru Central"


def test_duplicate_warehouse_code_is_rejected(client, make_warehouse):
    make_warehouse(code="BLR-01")
    response = client.post("/warehouses", json={"code": "BLR-01", "name": "Another"})
    assert response.status_code == 409


def test_warehouse_code_with_invalid_characters(client):
    response = client.post("/warehouses", json={"code": "BLR 01!", "name": "Bengaluru"})
    assert response.status_code == 422


def test_warehouse_requires_name(client):
    response = client.post("/warehouses", json={"code": "BLR-01"})
    assert response.status_code == 422


def test_unknown_fields_are_rejected(client):
    response = client.post("/warehouses", json={"code": "BLR-01", "name": "Bengaluru", "capacity": 10})
    assert response.status_code == 422


def test_list_warehouses_sorted_by_code(client, make_warehouse):
    make_warehouse(code="MUM-01", name="Mumbai")
    make_warehouse(code="BLR-01", name="Bengaluru")
    codes = [w["code"] for w in client.get("/warehouses").json()]
    assert codes == ["BLR-01", "MUM-01"]


def test_get_missing_warehouse_returns_404(client):
    response = client.get("/warehouses/999")
    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_new_warehouse_has_no_stock(client, make_warehouse):
    warehouse = make_warehouse()
    assert client.get(f"/warehouses/{warehouse['id']}/stock").json() == []
