"""Session 025: sorting the catalogue, and the exact end of the return period.

Runs on the SQLite stand-in:
    backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q qa/session_025
"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from retail.refund_flow import return_dates

from qa.session_005.serve_standin import practice_shop
from qa.session_005.standin import standin_app


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    app, engine = standin_app(tmp_path_factory.mktemp("sort") / "sort.db", inspector=False)
    with TestClient(app) as client:
        yield client
    engine.dispose()


def listed(browser, shop="juniper", **query):
    reply = browser.get(f"/api/v1/merchants/{shop}/products", params=query)
    assert reply.status_code == 200, reply.text
    return reply.json()["items"]


@pytest.mark.parametrize("shop", ["juniper", "harbor"])
def test_products_are_sorted_by_their_lowest_price(browser, shop):
    prices = [item["price_from_minor"] for item in listed(browser, shop)]
    assert len(set(prices)) > 2
    low = [item["price_from_minor"] for item in listed(browser, shop, sort="price_low")]
    high = [item["price_from_minor"] for item in listed(browser, shop, sort="price_high")]
    assert low == sorted(prices)
    assert high == sorted(prices, reverse=True)


def test_without_a_choice_products_stay_in_order_of_name(browser):
    names = [item["name"] for item in listed(browser)]
    assert names == [item["name"] for item in listed(browser, sort="name")]
    assert names == sorted(names)


def test_sorted_pages_repeat_and_miss_nothing(browser):
    whole = [item["id"] for item in listed(browser, sort="price_low")]
    pages = [
        item["id"]
        for offset in range(0, len(whole), 2)
        for item in listed(browser, sort="price_low", limit=2, offset=offset)
    ]
    assert pages == whole


def test_an_unknown_sort_is_refused(browser):
    reply = browser.get("/api/v1/merchants/juniper/products", params={"sort": "id; DROP TABLE"})
    assert reply.status_code == 422


@pytest.mark.parametrize(
    ("asked_at", "late"),
    [
        # Delivered on 1 June in Chicago, so 1 July counts until midnight there (05:00 UTC).
        (datetime(2027, 7, 2, 4, 59, 59, tzinfo=UTC), False),
        (datetime(2027, 7, 2, 5, 0, 0, tzinfo=UTC), True),
    ],
)
def test_the_thirtieth_day_counts_until_midnight_in_the_shop(asked_at, late):
    delivered = datetime(2027, 6, 1, 15, 0, tzinfo=UTC)
    dates = return_dates(datetime(2027, 5, 28, tzinfo=UTC), delivered, asked_at)
    assert dates["last_return_day"].isoformat() == "2027-07-01"
    assert dates["asked_late"] is late


@pytest.mark.parametrize("all_products, juniper, harbor", [(False, 9, 9), (True, 14, 12)])
def test_the_practice_shop_can_show_every_product_with_its_picture(
    tmp_path, all_products, juniper, harbor
):
    app, engine = practice_shop(
        tmp_path / "shop.db", False, ["http://127.0.0.1:5173"], all_products=all_products
    )
    try:
        with TestClient(app) as client:
            for shop, expected in (("juniper", juniper), ("harbor", harbor)):
                items = listed(client, shop, limit=100)
                assert len(items) == expected
                for item in items:
                    assert client.get(item["image"]["url"]).status_code == 200, item["name"]
    finally:
        engine.dispose()
