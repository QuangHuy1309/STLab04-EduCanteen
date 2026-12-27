"""API test REQ-08 đến REQ-12: đặt món, tồn kho, quyền sở hữu đơn, trạng thái và hợp đồng chung."""
import pytest
from jsonschema import validate

from schemas import ERROR, ORDER


def stock(api, dish_id):
    return api.get(f"/dishes/{dish_id}").json()["stock"]


def line(dish, quantity=1):
    return {"dish_id": dish["id"], "quantity": quantity}


@pytest.fixture
def placed(api, order, new_dish):
    """Một đơn PENDING của SV1: 3 suất của món mới (kho 20 -> 17)."""
    r = order(items=[line(new_dish, 3)])
    assert r.status_code == 201, r.text
    return r.json()


def move_to(api, staff_headers, order_id, state):
    """Đưa đơn PENDING đến trạng thái state bằng API."""
    if state == "CANCELLED":
        api.post(f"/orders/{order_id}/cancel", headers=staff_headers)
        return
    for step in ["PREPARING", "DONE"][: ["PREPARING", "DONE"].index(state) + 1]:
        api.patch(f"/orders/{order_id}/status", json={"status": step}, headers=staff_headers)


class TestReq08CreateOrder:
    def test_positive_order_returns_201_with_correct_total(self, order):
        r = order(items=[{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}])
        assert r.status_code == 201
        body = r.json()
        validate(body, ORDER)
        assert r.headers["Location"] == f"/orders/{body['id']}"
        assert (body["status"], body["student_id"]) == ("PENDING", 1)
        assert [x["unit_price"] for x in body["items"]] == [35_000, 15_000]   # expected tính từ dữ liệu gốc
        assert [x["line_total"] for x in body["items"]] == [70_000, 15_000]
        assert body["total"] == 85_000

    @pytest.mark.parametrize("quantity", [1, 10])
    def test_edge_quantity_bounds_are_accepted(self, order, new_dish, quantity):
        r = order(items=[line(new_dish, quantity)])
        assert r.status_code == 201
        assert r.json()["total"] == 12_000 * quantity

    def test_edge_five_lines_are_accepted(self, order):
        r = order(items=[{"dish_id": i, "quantity": 1} for i in (1, 2, 3, 6, 7)])
        assert r.status_code == 201
        assert r.json()["total"] == 35_000 + 30_000 + 40_000 + 15_000 + 18_000

    @pytest.mark.parametrize("items", [
        None, [], [{"dish_id": i, "quantity": 1} for i in (1, 2, 3, 4, 6, 7)],
        [{"dish_id": 1, "quantity": 0}], [{"dish_id": 1, "quantity": 11}],
        [{"dish_id": 1, "quantity": "2"}], [{"dish_id": "1", "quantity": 1}],
        [{"dish_id": 1, "quantity": 1}, {"dish_id": 1, "quantity": 2}],
    ])
    def test_negative_invalid_items_returns_422(self, order, items):
        r = order(items=items)
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert r.json()["error"]["field"] == "items"

    def test_negative_unknown_dish_returns_404(self, order):
        r = order(items=[{"dish_id": 9999, "quantity": 1}])
        assert (r.status_code, r.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")

    def test_negative_unknown_dish_is_checked_before_stock(self, order, create_dish):
        low = create_dish(stock=1).json()
        r = order(items=[line(low, 2), {"dish_id": 9999, "quantity": 1}])
        assert r.status_code == 404          # thứ tự của đề: món tồn tại (404) rồi mới đến tồn kho (409)

    def test_negative_staff_cannot_order(self, order, staff_headers):
        assert order(headers=staff_headers, items=[{"dish_id": 1, "quantity": 1}]).status_code == 403

    def test_negative_no_token_returns_401(self, api):
        r = api.post("/orders", json={"items": [{"dish_id": 1, "quantity": 1}]})
        assert r.status_code == 401


class TestReq09Stock:
    def test_positive_order_reduces_stock_exactly(self, api, order, create_dish):
        a, b = create_dish().json(), create_dish().json()
        assert order(items=[line(a, 3), line(b, 5)]).status_code == 201
        assert (stock(api, a["id"]), stock(api, b["id"])) == (17, 15)

    def test_edge_buy_all_stock_makes_dish_unavailable(self, api, order, create_dish):
        dish = create_dish(stock=2).json()
        assert order(items=[line(dish, 2)]).status_code == 201
        body = api.get(f"/dishes/{dish['id']}").json()
        assert (body["stock"], body["available"]) == (0, False)

    def test_edge_one_more_than_stock_returns_409(self, api, order, create_dish):
        dish = create_dish(stock=2).json()
        r = order(items=[line(dish, 3)])
        assert r.status_code == 409
        assert (r.json()["error"]["code"], r.json()["error"]["dish_id"]) == ("OUT_OF_STOCK", dish["id"])
        assert stock(api, dish["id"]) == 2

    def test_negative_partial_shortage_keeps_all_stock(self, api, order, create_dish):
        enough, short = create_dish(stock=20).json(), create_dish(stock=1).json()
        r = order(items=[line(enough, 3), line(short, 2)])
        assert (r.status_code, r.json()["error"]["dish_id"]) == (409, short["id"])
        assert (stock(api, enough["id"]), stock(api, short["id"])) == (20, 1)   # KHÔNG trừ món nào


class TestReq10OrderOwnership:
    @pytest.mark.parametrize("viewer", ["sv1_headers", "staff_headers"])
    def test_positive_owner_and_staff_can_view(self, api, placed, request, viewer):
        r = api.get(f"/orders/{placed['id']}", headers=request.getfixturevalue(viewer))
        assert (r.status_code, r.json()) == (200, placed)
        validate(r.json(), ORDER)

    def test_negative_other_student_cannot_view(self, api, placed, sv2_headers):
        r = api.get(f"/orders/{placed['id']}", headers=sv2_headers)          # SV2 đổi id trên URL
        assert (r.status_code, r.json()["error"]["code"]) == (403, "FORBIDDEN")
        assert "items" not in r.json()

    def test_negative_no_token_returns_401(self, api, placed):
        assert api.get(f"/orders/{placed['id']}").status_code == 401

    def test_edge_unknown_order_returns_404(self, api, sv1_headers):
        r = api.get("/orders/999999", headers=sv1_headers)
        assert (r.status_code, r.json()["error"]["code"]) == (404, "ORDER_NOT_FOUND")


class TestReq11Cancel:
    @pytest.mark.parametrize("who", ["sv1_headers", "staff_headers"])
    def test_positive_cancel_returns_stock(self, api, placed, new_dish, request, who):
        r = api.post(f"/orders/{placed['id']}/cancel", headers=request.getfixturevalue(who))
        assert (r.status_code, r.json()["status"]) == (200, "CANCELLED")
        assert stock(api, new_dish["id"]) == 20

    def test_edge_cancel_twice_returns_409_and_restocks_once(self, api, sv1_headers, placed, new_dish):
        path = f"/orders/{placed['id']}/cancel"
        api.post(path, headers=sv1_headers)
        r = api.post(path, headers=sv1_headers)
        assert r.status_code == 409
        assert stock(api, new_dish["id"]) == 20

    def test_negative_cancel_after_preparing_returns_409(self, api, staff_headers, sv1_headers, placed, new_dish):
        move_to(api, staff_headers, placed["id"], "PREPARING")
        r = api.post(f"/orders/{placed['id']}/cancel", headers=sv1_headers)
        assert r.status_code == 409
        assert stock(api, new_dish["id"]) == 17

    def test_negative_other_student_cannot_cancel(self, api, sv1_headers, sv2_headers, placed, new_dish):
        r = api.post(f"/orders/{placed['id']}/cancel", headers=sv2_headers)
        assert r.status_code == 403
        assert api.get(f"/orders/{placed['id']}", headers=sv1_headers).json()["status"] == "PENDING"
        assert stock(api, new_dish["id"]) == 17

    def test_negative_no_token_returns_401(self, api, placed):
        assert api.post(f"/orders/{placed['id']}/cancel").status_code == 401


BAD_REQUESTS = [
    ("GET", "/dishes?limit=abc", None),
    ("GET", "/dishes?limit=", None),
    ("GET", "/dishes?page=abc", None),
    ("GET", "/dishes/%C2%B2", None),                       # ký tự "²": isdigit() đúng nhưng int() lỗi
    ("GET", "/dishes?page=%C2%B2", None),
    ("GET", "/dishes/" + "9" * 5000, None),
    ("POST", "/auth/login", []),
    ("POST", "/auth/login", {"email": None, "password": None}),
    ("POST", "/auth/login", {"email": "x" * 10_000, "password": "x"}),
]


class TestReq12StatusAndContract:
    def test_positive_status_flow_to_done(self, api, staff_headers, placed):
        path = f"/orders/{placed['id']}/status"
        for step in ("PREPARING", "DONE"):
            r = api.patch(path, json={"status": step}, headers=staff_headers)
            assert (r.status_code, r.json()["status"]) == (200, step)
        assert api.get(f"/orders/{placed['id']}", headers=staff_headers).json()["status"] == "DONE"

    def test_negative_skip_step_returns_409(self, api, staff_headers, placed):
        r = api.patch(f"/orders/{placed['id']}/status", json={"status": "DONE"}, headers=staff_headers)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_TRANSITION")

    def test_negative_student_cannot_change_status(self, api, sv1_headers, placed):
        r = api.patch(f"/orders/{placed['id']}/status", json={"status": "PREPARING"}, headers=sv1_headers)
        assert r.status_code == 403

    @pytest.mark.parametrize("final", ["DONE", "CANCELLED"])
    @pytest.mark.parametrize("body", [{}, {"status": None}], ids=["empty", "null"])
    def test_negative_final_order_rejects_missing_status(self, api, staff_headers, placed, final, body):
        move_to(api, staff_headers, placed["id"], final)
        r = api.patch(f"/orders/{placed['id']}/status", json=body, headers=staff_headers)
        assert r.status_code == 409
        assert api.get(f"/orders/{placed['id']}", headers=staff_headers).json()["status"] == final

    @pytest.mark.parametrize("path", ["/dishes", "/dishes/1", "/dishes/9999", "/dishes?limit=99"])
    def test_positive_responses_are_json(self, api, path):
        assert api.get(path).headers["Content-Type"].startswith("application/json")

    @pytest.mark.parametrize("path", ["/dishes", "/dishes/1", "/dishes?category=drink"])
    def test_edge_response_time_under_500ms(self, api, path):
        assert api.get(path).elapsed.total_seconds() < 0.5                   # 5. thời gian

    @pytest.mark.parametrize("path", ["/dishes/9999", "/dishes/abc", "/dishes?page=0"])
    def test_negative_error_body_is_safe(self, api, path):
        r = api.get(path)
        validate(r.json(), ERROR)
        assert "Traceback" not in r.text and 'File "' not in r.text

    @pytest.mark.parametrize("method, path, body", BAD_REQUESTS, ids=[
        "limit-abc", "limit-empty", "page-abc", "id-superscript", "page-superscript",
        "id-5000-digits", "login-array", "login-null", "login-long"])
    def test_negative_bad_request_never_returns_5xx(self, api, method, path, body):
        r = api.request(method, path, json=body)
        assert 400 <= r.status_code < 500, f"-> {r.status_code}"
