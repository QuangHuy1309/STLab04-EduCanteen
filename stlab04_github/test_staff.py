"""API test REQ-04 đến REQ-07: đăng nhập, phân quyền STAFF, tạo/sửa/xóa món."""
import uuid

import pytest
from jsonschema import validate

from conftest import account, bearer, dish_payload
from schemas import DISH, ERROR, LOGIN

WRITE_METHODS = ["POST", "PATCH", "DELETE"]


def total_dishes(api):
    return api.get("/dishes", params={"limit": 20}).json()["total"]


def send_write(api, method, dish, headers):
    """Gửi một request ghi vào /dishes (POST tạo mới, PATCH/DELETE trên món đã cho)."""
    path = "/dishes" if method == "POST" else f"/dishes/{dish['id']}"
    body = {"POST": dish_payload(), "PATCH": {"price": 99_000}, "DELETE": None}[method]
    return api.request(method, path, json=body, headers=headers)


class TestReq04Login:
    @pytest.mark.parametrize("role, expected", [("STAFF", "STAFF"), ("SV1", "STUDENT")])
    def test_positive_login_returns_token(self, api, role, expected):
        r = api.post("/auth/login", json=account(role))
        assert r.status_code == 200
        validate(r.json(), LOGIN)
        assert r.json()["role"] == expected

    def test_negative_wrong_password_returns_401(self, api):
        r = api.post("/auth/login", json={**account("SV2"), "password": "sai-mat-khau"})
        bearer(api, "SV2")                       # đăng nhập đúng để đưa bộ đếm sai về 0
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
        assert "access_token" not in r.json()

    def test_negative_unknown_email_returns_401(self, api):
        email = f"khongco-{uuid.uuid4().hex[:6]}@edu.vn"      # email mới mỗi lần, không bị khóa dồn
        r = api.post("/auth/login", json={"email": email, "password": "x"})
        assert (r.status_code, r.json()["error"]["code"]) == (401, "INVALID_CREDENTIALS")

    @pytest.mark.parametrize("body, field", [
        ({"email": "a@edu.vn"}, "password"), ({"password": "x"}, "email"), ({}, "email"),
        ({"email": 123, "password": "x"}, "email"), ({"email": "a@edu.vn", "password": None}, "password"),
    ])
    def test_negative_missing_or_wrong_type_returns_422(self, api, body, field):
        r = api.post("/auth/login", json=body)
        assert r.status_code == 422
        assert r.json()["error"]["field"] == field

    def test_edge_two_wrong_then_correct_still_logs_in(self, api):
        sv2 = account("SV2")
        for _ in range(2):
            api.post("/auth/login", json={**sv2, "password": "sai"})
        assert api.post("/auth/login", json=sv2).status_code == 200

    def test_edge_fourth_attempt_after_three_wrong_is_blocked(self, api):
        sv3 = account("SV3")                     # tài khoản riêng: test này khóa tài khoản
        codes = [api.post("/auth/login", json={**sv3, "password": "sai"}).status_code for _ in range(3)]
        r = api.post("/auth/login", json=sv3)    # lần 4: đúng mật khẩu vẫn bị chặn
        assert codes == [401, 401, 401]
        assert (r.status_code, r.json()["error"]["code"]) == (429, "TOO_MANY_ATTEMPTS")


class TestReq05StaffOnly:
    @pytest.mark.parametrize("method", WRITE_METHODS)
    def test_negative_no_token_returns_401(self, api, new_dish, method):
        before = total_dishes(api)
        r = send_write(api, method, new_dish, headers={})
        assert (r.status_code, r.json()["error"]["code"]) == (401, "UNAUTHORIZED")
        assert api.get(f"/dishes/{new_dish['id']}").json() == new_dish       # dữ liệu không đổi
        assert total_dishes(api) == before

    @pytest.mark.parametrize("value", ["Bearer abc123", "abc123", "Bearer "])
    def test_negative_bad_token_returns_401(self, api, value):
        r = api.post("/dishes", json=dish_payload(), headers={"Authorization": value})
        assert r.status_code == 401

    @pytest.mark.parametrize("method", WRITE_METHODS)
    def test_negative_student_token_returns_403(self, api, sv1_headers, new_dish, method):
        before = total_dishes(api)
        r = send_write(api, method, new_dish, headers=sv1_headers)
        assert r.status_code == 403
        assert api.get(f"/dishes/{new_dish['id']}").json() == new_dish       # dữ liệu không đổi
        assert total_dishes(api) == before

    def test_positive_staff_token_is_accepted(self, create_dish):
        assert create_dish().status_code == 201


class TestReq06CreateDish:
    def test_positive_create_returns_201_and_location(self, api, create_dish):
        r = create_dish(category="DRINK", price=25_000, stock=7)
        assert r.status_code == 201
        body = r.json()
        validate(body, DISH)
        assert r.headers["Location"] == f"/dishes/{body['id']}"
        assert (body["price"], body["stock"], body["available"]) == (25_000, 7, True)
        assert api.get(r.headers["Location"]).json() == body                # đã lưu thật

    @pytest.mark.parametrize("changes", [
        {"price": 1_000}, {"price": 200_000}, {"stock": 0}, {"stock": 500},
        {"name": "Xô"}, {"name": "a" * 60},
    ])
    def test_edge_boundary_values_are_accepted(self, create_dish, changes):
        r = create_dish(**changes)
        assert r.status_code == 201
        assert r.json().items() >= changes.items()

    @pytest.mark.parametrize("changes, field", [
        ({"price": 999}, "price"), ({"price": 201_000}, "price"), ({"price": 1_500}, "price"),
        ({"price": "25000"}, "price"), ({"stock": -1}, "stock"), ({"stock": 501}, "stock"),
        ({"stock": 1.5}, "stock"), ({"name": "a"}, "name"), ({"name": "a" * 61}, "name"),
        ({"name": "   "}, "name"), ({"category": "PIZZA"}, "category"),
    ])
    def test_negative_invalid_field_returns_422(self, create_dish, changes, field):
        r = create_dish(**changes)
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("VALIDATION_ERROR", field)

    def test_negative_missing_field_returns_422(self, api, staff_headers):
        body = dish_payload()
        del body["price"]
        r = api.post("/dishes", json=body, headers=staff_headers)
        assert (r.status_code, r.json()["error"]["field"]) == (422, "price")

    def test_negative_duplicate_name_ignores_case_returns_409(self, create_dish):
        r = create_dish(name="CƠM GÀ XỐI MỠ")
        assert (r.status_code, r.json()["error"]["code"]) == (409, "DUPLICATE_NAME")

    def test_negative_broken_json_returns_400(self, api, staff_headers):
        headers = {**staff_headers, "Content-Type": "application/json"}
        r = api.post("/dishes", data='{"name": "A", ', headers=headers)
        assert (r.status_code, r.json()["error"]["code"]) == (400, "INVALID_JSON")

    def test_negative_wrong_content_type_returns_415(self, api, staff_headers):
        r = api.post("/dishes", data="name=A", headers={**staff_headers, "Content-Type": "text/plain"})
        assert r.status_code == 415


class TestReq07UpdateDeleteDish:
    def test_positive_patch_changes_only_given_field(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 15_000}, headers=staff_headers)
        assert r.status_code == 200
        assert api.get(f"/dishes/{new_dish['id']}").json() == {**new_dish, "price": 15_000}

    def test_positive_delete_returns_204_then_404(self, api, staff_headers, new_dish):
        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)
        assert (r.status_code, r.content) == (204, b"")
        assert api.get(f"/dishes/{new_dish['id']}").status_code == 404

    @pytest.mark.parametrize("method", ["PATCH", "DELETE"])
    def test_negative_unknown_dish_returns_404(self, api, staff_headers, method):
        r = api.request(method, "/dishes/9999", json={"price": 15_000}, headers=staff_headers)
        assert (r.status_code, r.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")

    def test_negative_patch_invalid_value_keeps_data(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 1_500}, headers=staff_headers)
        assert r.status_code == 422
        assert api.get(f"/dishes/{new_dish['id']}").json() == new_dish

    def test_negative_dish_in_pending_order_returns_409(self, api, staff_headers, new_dish, order):
        assert order(items=[{"dish_id": new_dish["id"], "quantity": 1}]).status_code == 201
        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "DISH_IN_USE")
        assert api.get(f"/dishes/{new_dish['id']}").status_code == 200      # món vẫn còn

    def test_edge_delete_allowed_after_order_cancelled(self, api, staff_headers, sv1_headers, new_dish, order):
        oid = order(items=[{"dish_id": new_dish["id"], "quantity": 1}]).json()["id"]
        api.post(f"/orders/{oid}/cancel", headers=sv1_headers)
        assert api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers).status_code == 204
