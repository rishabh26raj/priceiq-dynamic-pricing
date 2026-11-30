"""Public search results for interactive comparison when a retailer cannot be read."""

import asyncio
import re
from html import unescape
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

import httpx


# Search engines sometimes ignore site filters. Check the retailer and page type.
PRODUCT_SITES = {
    "blinkit": (("blinkit.com",), r"/prn/[^/]+/prid/\d+"),
    "bigbasket": (("bigbasket.com",), r"/pd/\d+/[^/]+"),
    "zepto": (("zepto.com", "zeptonow.com"), r"/pn/[^/]+/pvid/[\w-]+"),
    "instamart": (("swiggy.com",), r"/instamart/(?:item|p)/[\w-]+"),
}
SALE_PRICE = re.compile(r"\b(?:buy\s+(?:online\s+)?at|selling price|offer price|"
                        r"buy [\w &'-]{1,120} by [\w &'-]{1,50} at)\s*[:\-]?\s*(?:₹|Rs\.?)\s*"
                        r"(\d[\d,]{0,9}(?:\.\d{1,2})?)(?![\d,]|\.\d)", re.I)


def parse_results(xml: bytes, key: str, query: str) -> list[dict]:
    hosts, path = PRODUCT_SITES[key]
    terms = set(re.findall(r"[^\W\d_]+|\d+", query.casefold()))
    results = []
    seen = set()
    for item in ElementTree.fromstring(xml).findall("./channel/item"):
        url = (item.findtext("link") or "").strip()
        title = unescape(item.findtext("title") or "").strip()
        parts = urlsplit(url)
        product_page = bool(re.fullmatch(path, parts.path.rstrip("/")))
        brand_page = key == "bigbasket" and re.fullmatch(r"/pb/[\w-]+/[\w-]+/?", parts.path)
        if (parts.scheme != "https" or parts.netloc.lower().removeprefix("www.") not in hosts
                or not (product_page or brand_page) or parts.path in seen):
            continue
        words = set(re.findall(r"[^\W\d_]+|\d+", title.casefold()))
        if not title or not terms or not terms.issubset(words):
            continue
        seen.add(parts.path)
        description = unescape(item.findtext("description") or "")
        # Accept explicit sale prices only. Conflicting offers, MRP, delivery
        # fees and discount amounts cannot establish a single product price.
        prices = {float(n.replace(",", "")) for n in SALE_PRICE.findall(title + " " + description)}
        price = prices.pop() if product_page and len(prices) == 1 else None
        results.append({"title": title, "url": url, "price": price if price and price > 0 else None})
        if len(results) == 3:
            break
    return results


async def lookup(client: httpx.AsyncClient, key: str, query: str) -> dict:
    host = PRODUCT_SITES[key][0][0]
    if key == "instamart":
        host += "/instamart"
    term = f"site:{host} {query}"
    result = {"google_url": "https://www.google.com/search?" + urlencode({"q": term}), "items": []}
    try:
        async with asyncio.timeout(6):
            reply = await client.get("https://www.bing.com/search", params={"format": "rss", "q": term})
            if reply.status_code == 200 and len(reply.content) <= 256_000:
                result["items"] = parse_results(reply.content, key, query)
    except (httpx.HTTPError, TimeoutError, ElementTree.ParseError, ValueError):
        pass
    return result
