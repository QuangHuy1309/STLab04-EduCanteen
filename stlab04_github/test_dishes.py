"""API test REQ-01 đến REQ-03. Quy ước: lớp TestReqNN..., hàm test_positive_/negative_/edge_..."""
import pytest
from jsonschema import validate

from schemas import DISH, DISH_PAGE, ERROR


def ids(response):
    return [d["id"] for d in response.json()["items"]]


class TestReq01Pagination:
    def test_positive_default_page_has_5_items(self, api):
        r = api.get("/dishes")                                             # Act
        assert r.status_code == 200                                        # 1. status
        assert r.headers["Content-Type"].startswith("application/json")    # 2. header
        body = r.json()
        validate(body, DISH_PAGE)                                          # 4. schema
        assert (body["page"], body["limit"], len(body["items"])) == (1, 5, 5)   # 3. giá trị
        assert (body["total"], body["total_pages"]) == (10, 2)

    def test_positive_second_page_continues_first(self, api):
        r = api.get("/dishes", params={"page": 2, "limit": 5})
        assert r.status_code == 200
        assert ids(r) == [6, 7, 8, 9, 10]

    @pytest.mark.parametrize("page, limit, count", [(1, 1, 1), (1, 20, 10), (4, 3, 1), (99, 5, 0)])
    def test_edge_limit_bounds_and_last_pages(self, api, page, limit, count):
        r = api.get("/dishes", params={"page": page, "limit": limit})
        assert r.status_code == 200
        assert len(r.json()["items"]) == count

    @pytest.mark.parametrize("params, field", [
        ({"limit": 0}, "limit"), ({"limit": 21}, "limit"), ({"limit": -1}, "limit"),
        ({"limit": "abc"}, "limit"), ({"limit": ""}, "limit"), ({"limit": "1.5"}, "limit"),
        ({"page": 0}, "page"), ({"page": -1}, "page"), ({"page": "abc"}, "page"),
    ])
    def test_negative_invalid_param_returns_422(self, api, params, field):
        r = api.get("/dishes", params=params)
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("INVALID_PARAM", field)


class TestReq02Filter:
    @pytest.mark.parametrize("category, expected", [
        ("RICE", [1, 2]), ("NOODLE", [3, 4, 5]), ("DRINK", [6, 7, 8]), ("SNACK", [9, 10]),
    ])
    def test_positive_filter_by_category(self, api, category, expected):
        r = api.get("/dishes", params={"category": category, "limit": 20})
        assert r.status_code == 200
        validate(r.json(), DISH_PAGE)
        assert ids(r) == expected

    def test_positive_available_true_hides_sold_out(self, api):
        r = api.get("/dishes", params={"available": "true", "limit": 20})
        assert r.status_code == 200
        assert ids(r) == [1, 2, 3, 4, 5, 6, 7, 9, 10]                    # món 8 hết hàng
        assert all(d["stock"] > 0 for d in r.json()["items"])

    @pytest.mark.parametrize("category", ["drink", "Drink", "dRiNk"])
    def test_edge_category_ignores_case(self, api, category):
        r = api.get("/dishes", params={"category": category})
        assert ids(r) == [6, 7, 8]

    def test_edge_category_combined_with_available(self, api):
        r = api.get("/dishes", params={"category": "DRINK", "available": "true"})
        assert (ids(r), r.json()["total"]) == ([6, 7], 2)

    @pytest.mark.parametrize("category", ["PIZZA", "RICES", "' OR 1=1 --"])
    def test_negative_unknown_category_returns_422(self, api, category):
        r = api.get("/dishes", params={"category": category})
        assert r.status_code == 422
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("INVALID_PARAM", "category")


class TestReq03DishDetail:
    def test_positive_detail_matches_schema_and_values(self, api):
        r = api.get("/dishes/1")
        assert r.status_code == 200
        validate(r.json(), DISH)
        assert r.json() == {"id": 1, "name": "Cơm gà xối mỡ", "category": "RICE",
                            "price": 35_000, "stock": 20, "available": True}

    @pytest.mark.parametrize("dish_id, available", [(8, False), (10, True)])
    def test_edge_available_follows_stock(self, api, dish_id, available):
        body = api.get(f"/dishes/{dish_id}").json()
        assert body["available"] is available

    @pytest.mark.parametrize("dish_id", [0, 9999])
    def test_negative_unknown_id_returns_404(self, api, dish_id):
        r = api.get(f"/dishes/{dish_id}")
        assert r.status_code == 404
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "DISH_NOT_FOUND"

    @pytest.mark.parametrize("raw_id", ["abc", "-1", "1.5"])
    def test_negative_id_not_a_number_returns_422(self, api, raw_id):
        r = api.get(f"/dishes/{raw_id}")
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "INVALID_PARAM"
