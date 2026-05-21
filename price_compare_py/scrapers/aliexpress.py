import json
import re
import requests
from bs4 import BeautifulSoup

BASE = "https://www.aliexpress.com"
USD_TO_KES = 130

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.aliexpress.com/",
    "Upgrade-Insecure-Requests": "1",
}


def _parse_usd(text: str):
    cleaned = re.sub(r"[^\d.]", "", text or "")
    try:
        val = float(cleaned)
        return int(val * USD_TO_KES) if val > 0 else None
    except ValueError:
        return None


def _extract_from_script(html: str) -> list:
    """
    AliExpress embeds product data as JSON inside a script tag.
    Try to extract it before falling back to DOM parsing.
    """
    patterns = [
        r'window\._dida_config_\._init_data_\s*=\s*(\{.*?\});\s*</script>',
        r'"mods":\{"itemList":\{"content":(\[.*?\])',
    ]
    for pat in patterns:
        m = re.search(pat, html, re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(1))
                items = (
                    data.get("data", {})
                        .get("root", {})
                        .get("fields", {})
                        .get("mods", {})
                        .get("itemList", {})
                        .get("content", [])
                )
                results = []
                for item in items[:8]:
                    try:
                        title = item.get("title", {}).get("displayTitle", "")
                        price_info = item.get("prices", {}).get("salePrice", {})
                        price_usd_str = price_info.get("minPrice", "") or price_info.get("formattedPrice", "")
                        price_kes = _parse_usd(str(price_usd_str))
                        product_id = item.get("productId", "")
                        if not (title and price_kes and product_id):
                            continue
                        results.append({
                            "platform": "AliExpress",
                            "product": title,
                            "price": price_kes,
                            "delivery": "14-30 days (international)",
                            "rating": round(float(item.get("evaluation", {}).get("starRating", 0) or 0), 1),
                            "url": f"{BASE}/item/{product_id}.html",
                        })
                    except Exception:
                        continue
                if results:
                    return results
            except Exception:
                pass
    return []


def scrape_aliexpress(query: str) -> list:
    url = f"{BASE}/wholesale?SearchText={requests.utils.quote(query)}&SortType=default"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception:
        return []

    # First try the embedded JSON approach
    results = _extract_from_script(resp.text)
    if results:
        return results

    # Fallback: DOM parsing (works if AliExpress serves SSR content)
    soup = BeautifulSoup(resp.text, "html.parser")
    items = (
        soup.select(".search-card-item")
        or soup.select("[class*='search-item']")
        or soup.select("[class*='product-item']")
        or soup.select("a[href*='/item/']")
    )

    dom_results = []
    for item in items[:8]:
        try:
            name_el = (
                item.select_one("[class*='title']")
                or item.select_one("h3")
                or item.select_one("h2")
            )
            price_el = (
                item.select_one("[class*='price']")
                or item.select_one("[class*='Price']")
            )
            link_el = item if item.name == "a" else item.select_one("a[href*='/item/']")

            if not (name_el and price_el and link_el):
                continue

            price_kes = _parse_usd(price_el.get_text())
            if not price_kes:
                continue

            href = link_el.get("href", "")
            dom_results.append({
                "platform": "AliExpress",
                "product": name_el.get_text(strip=True),
                "price": price_kes,
                "delivery": "14-30 days (international)",
                "rating": 0.0,
                "url": href if href.startswith("http") else BASE + href,
            })
        except Exception:
            continue

    return dom_results
