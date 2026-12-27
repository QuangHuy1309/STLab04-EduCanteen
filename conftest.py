"""Cấu hình chung cho test EduCanteen API: base URL, client có timeout, token, dữ liệu tự tạo và tự dọn."""
import os
import uuid

import pytest
import requests

TIMEOUT = 5                                  # giây: không bao giờ treo mãi


class ApiClient(requests.Session):
    """requests.Session gắn sẵn base URL (đọc từ biến môi trường API_BASE) và timeout."""

    def request(self, method, path, **kwargs):
        base_url = os.environ.get("API_BASE")
        if not base_url:
            pytest.exit("Chưa đặt biến môi trường API_BASE")
        kwargs.setdefault("timeout", TIMEOUT)
        return super().request(method, base_url + path, **kwargs)


@pytest.fixture(scope="session")
def api():
    with ApiClient() as client:
        yield client


def account(role):
    """Đọc tài khoản test từ biến môi trường, không viết mật khẩu vào file test."""
    email, password = os.environ.get(f"{role}_EMAIL"), os.environ.get(f"{role}_PASSWORD")
    if not email or not password:
        pytest.exit(f"Chưa đặt biến môi trường {role}_EMAIL / {role}_PASSWORD")
    return {"email": email, "password": password}


def bearer(api, role):
    r = api.post("/auth/login", json=account(role))
    assert r.status_code == 200, f"Không đăng nhập được {role}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def staff_headers(api):
    return bearer(api, "STAFF")


@pytest.fixture(scope="session")
def sv1_headers(api):
    return bearer(api, "SV1")


@pytest.fixture(scope="session")
def sv2_headers(api):
    return bearer(api, "SV2")


def dish_payload(**changes):
    """Body hợp lệ cho POST /dishes; mỗi lần gọi một tên món mới."""
    return {"name": f"Món test {uuid.uuid4().hex[:8]}", "category": "SNACK",
            "price": 12_000, "stock": 20, **changes}


@pytest.fixture
def create_dish(api, staff_headers):
    """Factory: tạo món bằng API, ghi lại id, sau test xóa hết (kể cả khi test FAIL)."""
    created = []

    def _create(**changes):
        r = api.post("/dishes", json=dish_payload(**changes), headers=staff_headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _create
    for did in created:
        api.delete(f"/dishes/{did}", headers=staff_headers)


@pytest.fixture
def new_dish(create_dish):
    """Một món mới: giá 12.000, tồn kho 20."""
    r = create_dish()
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def order(api, staff_headers, sv1_headers, create_dish):
    """Factory đặt món. Sau test hủy các đơn còn PENDING để trả lại kho.

    Phụ thuộc create_dish nên được dọn TRƯỚC (hủy đơn xong mới xóa được món).
    """
    created = []

    def _order(headers=None, items=None):
        r = api.post("/orders", json={"items": items}, headers=headers or sv1_headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _order
    for oid in created:
        api.post(f"/orders/{oid}/cancel", headers=staff_headers)     # đơn không còn PENDING -> 409, bỏ qua
