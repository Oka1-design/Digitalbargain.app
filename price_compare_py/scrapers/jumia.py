import re
import requests
from bs4 import BeautifulSoup

BASE = "https://www.jumia.co.ke"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Referer": "https://www.jumia.co.ke/",
}


def _parse_price(text):
    cleaned = re.sub(r"[^\d.]", "", text or "")
    try:
        return int(float(cleaned))
    except ValueError:
        return None


def _parse_rating(text):
    try:
        return round(float((text or "0").strip()), 1)
    except ValueError:
        return 0.0


def scrape_jumia(query):
    url = f"{BASE}/catalog/?q={requests.utils.quote(query)}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        resp.raise_for_status()
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    articles = soup.select("article.prd") or soup.select("article[class*='prd']")

    results = []
    for article in articles[:8]:
        try:
            link_el = article.select_one("a.core") or article.select_one("a[href]")
            name_el = (
                article.select_one("h3.name")
                or article.select_one("[class*='name']")
                or article.select_one("h3")
            )
            price_el = (
                article.select_one("div.prc")
                or article.select_one("[class='prc']")
                or article.select_one("[class*='prc']")
            )
            rating_el = article.select_one(".stars i") or article.select_one("[class*='star'] i")

            if not (link_el and name_el and price_el):
                continue

            href = link_el.get("href", "")
            price = _parse_price(price_el.get_text())
            if not price:
                continue

            results.append({
                "platform": "Jumia Kenya",
                "product": name_el.get_text(strip=True),
                "price": price,
                "delivery": "2-4 days",
                "rating": _parse_rating(rating_el.get_text() if rating_el else "0"),
                "url": BASE + href if href.startswith("/") else href,
            })
        except Exception:
            continue

    return results
