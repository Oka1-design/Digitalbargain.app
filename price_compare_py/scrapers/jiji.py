import re
import requests
from bs4 import BeautifulSoup

BASE = "https://jiji.co.ke"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-KE,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://jiji.co.ke/",
}


def _parse_price(text):
    cleaned = re.sub(r"[^\d.]", "", text or "")
    try:
        val = int(float(cleaned))
        return val if val > 0 else None
    except ValueError:
        return None


def scrape_jiji(query):
    url = f"{BASE}/search?query={requests.utils.quote(query)}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        resp.raise_for_status()
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    items = (
        soup.select("article.b-advert")
        or soup.select("[class*='b-list-advert__item']")
        or soup.select("[class*='qa-advert']")
        or soup.select("article[class*='advert']")
        or soup.select("div[class*='advert-list'] article")
    )

    results = []
    for item in items[:8]:
        try:
            name_el = (
                item.select_one("[class*='qa-advert-title']")
                or item.select_one("[class*='title']")
                or item.select_one("h3")
                or item.select_one("h2")
            )
            price_el = (
                item.select_one("[class*='qa-advert-price']")
                or item.select_one("[class*='price']")
            )
            link_el = item.select_one("a[href]")

            if not (name_el and price_el and link_el):
                continue

            href = link_el.get("href", "")
            price = _parse_price(price_el.get_text())
            if not price:
                continue

            results.append({
                "platform": "Jiji Kenya",
                "product": name_el.get_text(strip=True),
                "price": price,
                "delivery": "Pickup / negotiate",
                "rating": 0.0,
                "url": BASE + href if href.startswith("/") else href,
            })
        except Exception:
            continue

    return results
