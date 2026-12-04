import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    # `with` để chạy lifespan: mở pool + nạp seed. Dùng chung cả phiên test.
    with TestClient(app) as c:
        yield c
