"""
Fetch headlines from https://seekingalpha.com/market-news

Install:
    pip install requests beautifulsoup4
    pip install playwright && playwright install chromium   # only for --scroll mode

Usage:
    python seekingalpha_news.py                 # static HTML (latest ~25 items)
    python seekingalpha_news.py --scroll 10     # scroll 10 times to load more (needs Playwright)
    python seekingalpha_news.py --out news.json

NOTE: Seeking Alpha's Terms of Use restrict automated scraping and the site uses
bot protection, so requests may get a 403/CAPTCHA. Check the ToS and robots.txt,
keep the request rate low, and prefer their official/licensed data feeds for
anything beyond personal use.
"""
import argparse
import json
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://seekingalpha.com"
URL = f"{BASE}/market-news"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
NEWS_HREF = re.compile(r"^/news/\d+")          # e.g. /news/4512345-some-headline
TICKER_HREF = re.compile(r"^/symbol/([A-Z.\-]+)")


def parse(html: str) -> list[dict]:
    """Extract news items from page HTML, de-duplicated by URL."""
    soup = BeautifulSoup(html, "html.parser")
    items, seen = [], set()

    for a in soup.find_all("a", href=NEWS_HREF):
        link = urljoin(BASE, a["href"].split("?")[0])
        title = a.get_text(" ", strip=True)
        if not title or link in seen:
            continue
        seen.add(link)

        # Look in the surrounding list item / article for tickers and timestamp.
        container = a.find_parent(["article", "li"]) or a.parent
        tickers = sorted({
            m.group(1)
            for t in container.find_all("a", href=TICKER_HREF)
            if (m := TICKER_HREF.match(t["href"]))
        })
        time_tag = container.find("time")
        items.append({
            "title": title,
            "url": link,
            "tickers": tickers,
            "published": (time_tag.get("datetime") or time_tag.get_text(strip=True))
            if time_tag else None,
        })
    return items


def fetch_static() -> str:
    r = requests.get(URL, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.text


def fetch_with_scroll(scrolls: int, pause: float = 2.0) -> str:
    """Render the page in a real browser and scroll to trigger lazy loading."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=HEADERS["User-Agent"])
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        for _ in range(scrolls):
            page.mouse.wheel(0, 20000)
            page.wait_for_timeout(int(pause * 1000))
        html = page.content()
        browser.close()
    return html


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scroll", type=int, default=0,
                    help="scroll N times with a headless browser to load more news")
    ap.add_argument("--out", help="write results to this JSON file")
    args = ap.parse_args()

    html = fetch_with_scroll(args.scroll) if args.scroll else fetch_static()
    news = parse(html)

    if not news:
        print("No items found - the page may be blocking the request or its markup changed.")
        return

    for n in news:
        tick = f" [{', '.join(n['tickers'])}]" if n["tickers"] else ""
        print(f"- {n['title']}{tick}\n  {n['url']}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(news, f, indent=2, ensure_ascii=False)
        print(f"\nSaved {len(news)} items to {args.out}")


if __name__ == "__main__":
    main()