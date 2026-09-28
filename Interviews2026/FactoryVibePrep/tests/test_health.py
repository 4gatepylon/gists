def test_hello(client):
    assert client.get("/").json() == {"message": "Hello, world"}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok"}


def test_openapi_builds(client):
    assert client.get("/openapi.json").status_code == 200
