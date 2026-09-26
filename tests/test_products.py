def test_create_product_normalises_sku(client):
    response = client.post("/products", json={"sku": "  kb-001 ", "name": "Keyboard"})
    assert response.status_code == 201
    body = response.json()
    assert body["sku"] == "KB-001"
    assert body["unit"] == "pcs"


def test_duplicate_sku_is_rejected(client, make_product):
    make_product(sku="KB-001")
    response = client.post("/products", json={"sku": "KB-001", "name": "Another keyboard"})
    assert response.status_code == 409
    assert "KB-001" in response.json()["detail"]


def test_duplicate_sku_is_case_insensitive(client, make_product):
    make_product(sku="KB-001")
    response = client.post("/products", json={"sku": "kb-001", "name": "Lowercase copy"})
    assert response.status_code == 409


def test_sku_with_invalid_characters(client):
    response = client.post("/products", json={"sku": "KB_001#", "name": "Keyboard"})
    assert response.status_code == 422


def test_sku_too_short(client):
    response = client.post("/products", json={"sku": "K", "name": "Keyboard"})
    assert response.status_code == 422


def test_product_requires_name(client):
    response = client.post("/products", json={"sku": "KB-001"})
    assert response.status_code == 422


def test_get_missing_product_returns_404(client):
    assert client.get("/products/42").status_code == 404


def test_update_product_details(client, make_product):
    product = make_product()
    response = client.patch(f"/products/{product['id']}", json={"name": "Wireless Keyboard"})
    assert response.status_code == 200
    assert response.json()["name"] == "Wireless Keyboard"
    assert response.json()["sku"] == product["sku"]


def test_sku_cannot_be_changed(client, make_product):
    product = make_product()
    response = client.patch(f"/products/{product['id']}", json={"sku": "NEW-SKU"})
    assert response.status_code == 422


def test_search_products(client, make_product):
    make_product(sku="KB-001", name="Mechanical Keyboard")
    make_product(sku="MS-001", name="Optical Mouse")
    results = client.get("/products", params={"search": "mouse"}).json()
    assert [p["sku"] for p in results] == ["MS-001"]


def test_product_stock_across_warehouses(client, make_warehouse, make_product, stock_in):
    blr = make_warehouse(code="BLR-01")
    mum = make_warehouse(code="MUM-01", name="Mumbai")
    product = make_product()
    stock_in(blr["id"], product["id"], 30)
    stock_in(mum["id"], product["id"], 12)

    body = client.get(f"/products/{product['id']}/stock").json()
    assert body["total_quantity"] == 42
    assert {lvl["warehouse_code"]: lvl["quantity"] for lvl in body["levels"]} == {"BLR-01": 30, "MUM-01": 12}
