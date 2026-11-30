import asyncio

import httpx
import pytest

from app.services.competitors import adapters, service
from app.services.competitors import web_search


def test_indexed_prices_are_relevant_retailer_product_links_only():
    url = "https://www.zepto.com/pn/amul-butter/pvid/example"
    def item(link, title, description=""):
        return f"<item><link>{link}</link><title>{title}</title><description>{description}</description></item>"
    items = [
        item(url.replace("zepto.com", "zepto.com.example"), "Amul Butter"),
        item(url.replace("/pn/", "/search/"), "Amul Butter"),
        item(url, "Peanut Butter - Buy at ₹99"),
        item(url, "Amul Butter - Buy at ₹325"),
        item(url, "Amul Butter - Buy at ₹325"),
        item(url + "2", "Amul Butter", "MRP ₹350. Save ₹50."),
        item(url + "3", "Amul Butter - Buy at ₹250", "Offer price ₹200"),
    ]
    xml = ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()
    matches = web_search.parse_results(xml, "zepto", "amul butter")
    assert [match["price"] for match in matches] == [325, None, None]
    assert matches[0]["url"] == url
    assert web_search.parse_results(xml, "zepto", "amul butter 500g") == []


def test_web_search_failure_keeps_google_link():
    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(429))
        async with httpx.AsyncClient(transport=transport) as client:
            return await web_search.lookup(client, "bigbasket", "tea & milk")
    result = asyncio.run(run())
    assert result["items"] == []
    assert "site%3Abigbasket.com+tea+%26+milk" in result["google_url"]


@pytest.mark.parametrize(("adapter", "platform"), [
    (adapters.BigBasketAdapter(), "BigBasket"),
    (adapters.InstamartAdapter(), "Swiggy"),
    (adapters.ZeptoAdapter(), "Zepto"),
])
def test_location_feed(monkeypatch, adapter, platform):
    location = adapters.Location(12.97, 77.59)
    product = {"id": 42, "quantity": "500 ml", "name": "Milk", "offer_price": 27, "mrp": 30, "available": False}
    data = {"query": "milk", "platform": platform, "lat": location.lat, "lon": location.lon,
            "products": [product, product, {**product, "offer_price": "NaN"}]}

    async def respond(client, url, *, params, headers):
        assert params == {"platform": platform, "q": "milk", "lat": location.lat, "lon": location.lon}
        assert headers["X-API-Key"] == "test"
        return httpx.Response(200, json={"status": "success", "data": data}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", respond)
    monkeypatch.setattr(adapters.get_settings(), "quickcommerce_api_key", "test")
    result = asyncio.run(adapter.search("milk", location))
    assert result.status == "LIVE"
    assert result.listings == [adapters.Listing("42", "Milk", "500 ml", 27, 30, 10, False, None)]
    data["lat"] = 19.07
    result = asyncio.run(adapter.search("milk", location))
    assert result.status == "UNAVAILABLE" and result.listings == []


def test_missing_linked_id_cannot_match_a_different_pack():
    other = adapters.Listing("2", "Amul Butter", "500 g", 250, None, None, True, None)
    assert service._find([other], "1", "Amul Butter") is None
    assert service._find([other], None, "Amul Butter", "100 g") is None
    assert service._find([other], None, "Amul Butter", "500g") == other
