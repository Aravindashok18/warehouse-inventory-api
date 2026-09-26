def set_reorder(client, warehouse, product, level):
    response = client.put(
        "/stock/reorder-level",
        json={"warehouse_id": warehouse["id"], "product_id": product["id"], "reorder_level": level},
    )
    assert response.status_code == 200


def test_low_stock_alert_when_below_threshold(client, make_warehouse, make_product, stock_in):
    warehouse, product = make_warehouse(), make_product()
    stock_in(warehouse["id"], product["id"], 4)
    set_reorder(client, warehouse, product, 10)

    alerts = client.get("/alerts/low-stock").json()
    assert len(alerts) == 1
    assert alerts[0]["sku"] == product["sku"]
    assert alerts[0]["shortfall"] == 6


def test_alert_triggers_at_exact_threshold(client, make_warehouse, make_product, stock_in):
    warehouse, product = make_warehouse(), make_product()
    stock_in(warehouse["id"], product["id"], 10)
    set_reorder(client, warehouse, product, 10)
    alerts = client.get("/alerts/low-stock").json()
    assert len(alerts) == 1
    assert alerts[0]["shortfall"] == 0


def test_no_alert_when_above_threshold(client, make_warehouse, make_product, stock_in):
    warehouse, product = make_warehouse(), make_product()
    stock_in(warehouse["id"], product["id"], 50)
    set_reorder(client, warehouse, product, 10)
    assert client.get("/alerts/low-stock").json() == []


def test_stock_out_can_trigger_alert(client, make_warehouse, make_product, stock_in):
    warehouse, product = make_warehouse(), make_product()
    stock_in(warehouse["id"], product["id"], 15)
    assert client.get("/alerts/low-stock").json() == []

    client.post("/stock/out", json={"warehouse_id": warehouse["id"], "product_id": product["id"], "quantity": 7})
    alerts = client.get("/alerts/low-stock").json()
    assert [a["quantity"] for a in alerts] == [8]


def test_filter_alerts_by_warehouse(client, make_warehouse, make_product, stock_in):
    blr = make_warehouse(code="BLR-01")
    mum = make_warehouse(code="MUM-01", name="Mumbai")
    product = make_product()
    stock_in(blr["id"], product["id"], 2)
    stock_in(mum["id"], product["id"], 3)

    alerts = client.get("/alerts/low-stock", params={"warehouse_id": mum["id"]}).json()
    assert [a["warehouse_code"] for a in alerts] == ["MUM-01"]


def test_filter_alerts_by_unknown_warehouse(client):
    assert client.get("/alerts/low-stock", params={"warehouse_id": 77}).status_code == 404
