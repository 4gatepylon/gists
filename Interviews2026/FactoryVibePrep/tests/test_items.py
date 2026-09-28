def test_create_and_get_item(client):
    r = client.post("/items", json={"name": "widget"})
    assert r.status_code == 201
    item = r.json()
    assert item["name"] == "widget"

    assert client.get(f"/items/{item['id']}").json() == item
    assert client.get("/items").json() == [item]


def test_list_seeded_items(demo_client):
    names = [i["name"] for i in demo_client.get("/items").json()]
    assert names == ["widget", "gadget", "gizmo"]


def test_get_missing_item_404(client):
    assert client.get("/items/999").status_code == 404


def test_create_item_validation_422(client):
    assert client.post("/items", json={"name": ""}).status_code == 422
    assert client.post("/items", json={}).status_code == 422
