import re
import requests
from bs4 import BeautifulSoup

BASE = "https://www.amazon.com"
USD_TO_KES = 130

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Sec-Ch-Ua": '"Not-A.Brand";v="99", "Chromium";v="124"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}


def _parse_usd(text: str):
    cleaned = re.sub(r"[^\d.]", "", text or "")
    try:
        val = float(cleaned)
        return int(val * USD_TO_KES) if val > 0 else None
    except ValueError:
        return None


def _parse_rating(text: str) -> float:
    m = re.search(r"([\d.]+)\s+out of", text or "")
    if m:
        try:
            return round(float(m.group(1)), 1)
        except ValueError:
            pass
    return 0.0


def scrape_amazon(query: str) -> list:
    url = f"{BASE}/s?k={requests.utils.quote(query)}"
    session = requests.Session()
    try:
        resp = session.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")

    items = (
        soup.select("div[data-component-type='s-search-result']")
        or soup.select("div[data-asin]:not([data-asin=''])")
        or soup.select(".s-result-item[data-asin]")
    )

    results = []
    for item in items[:8]:
        try:
            name_el = (
                item.select_one("h2 a span")
                or item.select_one("h2 span.a-text-normal")
                or item.select_one("h2 span")
            )
            # a-offscreen holds the full price string e.g. "$29.99"
            price_el = (
                item.select_one("span.a-price > span.a-offscreen")
                or item.select_one("span.a-price-whole")
            )
            link_el = (
                item.select_one("h2 a.a-link-normal")
                or item.select_one("h2 a[href]")
            )
            rating_el = item.select_one("span.a-icon-alt")

            if not (name_el and price_el and link_el):
                continue

            price_kes = _parse_usd(price_el.get_text())
            if not price_kes:
                continue

            href = link_el.get("href", "")
            results.append({
                "platform": "Amazon",
                "product": name_el.get_text(strip=True),
                "price": price_kes,
                "delivery": "7-21 days (international)",
                "rating": _parse_rating(rating_el.get_text() if rating_el else ""),
                "url": BASE + href if href.startswith("/") else href,
            })
        except Exception:
            continue

    return results
