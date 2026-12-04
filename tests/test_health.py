from fastapi.testclient import TestClient

from app.main import app


def test_livez():
    # Không dùng `with` nên lifespan không chạy: không cần DB cho test này.
    client = TestClient(app)
    r = client.get("/livez")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
