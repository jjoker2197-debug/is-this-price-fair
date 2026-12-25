"""Live price research: looks a bill line up on the internet and turns what it finds into a range with links.

Two sources, both official interfaces:
  1. Open Prices (prices.openfoodfacts.org): shelf prices people photographed in shops, mostly Europe. No key needed.
     Used for loose fruit, vegetables and other goods with a clear category.
  2. Tavily web search (api.tavily.com): any item in any country. Needs a free key in TAVILY_API_KEY.
     Prices are read out of the pages' text; at least two different websites must agree before a range is shown.

Only the item's words, the place's name and the currency are sent. Never the photo, the shop's name or the whole bill.
Answers, also empty ones, are kept for two weeks (store.live_prices), so the same question is not asked twice.
"""

from __future__ import annotations

import logging
import math
import os
import re
import statistics
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from .amounts import parse_amount

log = logging.getLogger(__name__)

MAX_LINES = 8          # lines looked up per bill
PLAUSIBLE = 8.0        # a found price more than 8 times off the known or charged price is about something else
MIN_SITES = 2

# How prices are written: symbols and words per currency. Shared signs ("$") count for the bill's own currency only.
SIGNS: dict[str, tuple[str, ...]] = {
    "INR": ("₹", "rs.", "rs", "inr", "rupees"), "USD": ("$", "us$", "usd", "dollars"), "EUR": ("€", "eur", "euros", "euro"),
    "GBP": ("£", "gbp", "pounds"), "PKR": ("rs.", "rs", "pkr"), "NPR": ("rs.", "rs", "npr"), "LKR": ("rs.", "rs", "lkr"),
    "BDT": ("৳", "tk", "bdt", "taka"), "NGN": ("₦", "ngn", "naira"), "KES": ("ksh", "kes", "kshs"), "GHS": ("gh₵", "₵", "ghs"),
    "ZAR": ("r", "zar"), "AED": ("aed", "dhs", "dh"), "SAR": ("sar", "sr"), "QAR": ("qar", "qr"), "IDR": ("rp.", "rp", "idr"),
    "PHP": ("₱", "php"), "MYR": ("rm", "myr"), "SGD": ("s$", "$", "sgd"), "THB": ("฿", "thb", "baht"),
    "VND": ("₫", "vnd", "đ"), "JPY": ("¥", "￥", "jpy", "yen", "円"), "CNY": ("¥", "￥", "cny", "rmb", "元"), "KRW": ("₩", "krw", "원"),
    "BRL": ("r$", "brl", "reais"), "MXN": ("$", "mxn", "mx$"), "CAD": ("$", "cad", "c$", "ca$"), "AUD": ("$", "aud", "a$", "au$"),
    "NZD": ("$", "nzd", "nz$"), "CHF": ("chf", "fr."), "SEK": ("kr", "sek"), "NOK": ("kr", "nok"), "DKK": ("kr", "dkk"),
    "PLN": ("zł", "pln"), "TRY": ("₺", "tl", "try"), "RUB": ("₽", "rub", "руб"), "UAH": ("₴", "uah", "грн"), "ILS": ("₪", "ils", "nis"),
    "EGP": ("egp", "e£"), "COP": ("$", "cop"), "ARS": ("$", "ars"), "CLP": ("$", "clp"), "PEN": ("s/", "pen"),
}
_NUMBER = r"(\d{1,3}(?:[,.\u00a0 ]\d{2,3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_TIMES = {"k": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "crore": 1e7, "million": 1e6}

# Goods Open Prices knows by category: catalogue words -> its category tag. Prices there are per kilogram.
OPEN_PRICES_TAGS = {
    "tomato": "en:tomatoes", "onion": "en:onions", "potato": "en:potatoes", "carrot": "en:carrots", "banana": "en:bananas",
    "apple": "en:apples", "orange": "en:oranges", "lemon": "en:lemons", "cucumber": "en:cucumbers", "garlic": "en:garlic",
    "ginger": "en:ginger", "grapes": "en:grapes", "mango": "en:mangoes", "strawberries": "en:strawberries",
    "broccoli": "en:broccoli", "cauliflower": "en:cauliflowers", "spinach": "en:spinachs", "mushrooms": "en:mushrooms",
    "capsicum": "en:bell-peppers", "brinjal": "en:aubergines",
}


def _price_pattern(currency: str) -> re.Pattern[str]:
    signs = SIGNS.get(currency, ()) + (currency.lower(),)
    alt = "|".join(re.escape(s) for s in sorted(set(signs), key=len, reverse=True))
    times = "|".join(sorted(_TIMES, key=len, reverse=True))
    return re.compile(rf"(?<![\w$])(?:{alt})\s?{_NUMBER}(?:\s?({times})\b)?(?!\s?%)"
                      rf"|(?<![\w.,$]){_NUMBER}(?:\s?({times}))?\s?(?:{alt})(?![\w])", re.IGNORECASE)


def prices_in(text: str, currency: str, decimal_sep: str = ".") -> list[float]:
    """Every price written in this currency in a piece of web text."""
    out = []
    for m in _price_pattern(currency).finditer(text):
        number, times = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        value = parse_amount(number.replace(" ", "\u00a0"), decimal_sep)
        if value is not None and value > 0:
            out.append(float(value * Decimal(str(_TIMES.get((times or "").lower(), 1)))))
    return out


def range_from(pages: list[dict], currency: str, near: float, decimal_sep: str = ".") -> dict | None:
    """A price range from search results [{title, url, content}], or None when too few websites agree.

    Each website counts once, by its middle plausible price, so one long price list cannot outvote the others.
    """
    by_site: dict[str, dict] = {}
    for page in pages:
        url = str(page.get("url") or "")
        site = urlsplit(url).netloc.removeprefix("www.")
        if not url.startswith("https://") or not site or site in by_site:
            continue
        found = [p for p in prices_in(f"{page.get('title', '')}\n{page.get('content', '')}", currency, decimal_sep)
                 if near / PLAUSIBLE <= p <= near * PLAUSIBLE]
        if found:
            by_site[site] = {"source": site, "url": url, "price": round(statistics.median(found), 2)}
    if len(by_site) < MIN_SITES:
        return None
    middle = statistics.median(s["price"] for s in by_site.values())
    kept = [s for s in by_site.values() if middle / 3 <= s["price"] <= middle * 3]  # drop the odd one out
    if len(kept) < MIN_SITES:
        return None
    prices = sorted(s["price"] for s in kept)
    return _range(prices, sorted(kept, key=lambda s: abs(math.log(s["price"] / middle))))


def _range(prices: list[float], sources: list[dict]) -> dict:
    """The spread of what was found, widened a little because a few prices never show the whole market."""
    low, high = prices[0], prices[-1]
    if len(prices) >= 8:  # enough to leave out the cheapest and dearest tenth
        cut = len(prices) // 10
        low, high = prices[cut], prices[-1 - cut]
    return {"low": low * 0.9, "typical": statistics.median(prices), "high": high * 1.1, "sources": sources[:6]}


class Researcher:
    def __init__(self, key: str | None = None, daily_limit: int | None = None, client: httpx.Client | None = None):
        self.key = key if key is not None else os.environ.get("TAVILY_API_KEY", "").strip()
        # The free plan has 1,000 searches a month: 32 a day never runs out before the month does.
        self.daily_limit = daily_limit if daily_limit is not None else int(os.environ.get("TAVILY_DAILY_LIMIT", "32"))
        self.http = client or httpx.Client(timeout=12, headers={"User-Agent": "price-check-app/1.0"})
        self._lock = threading.Lock()
        self._day, self._used = date.today(), 0

    @property
    def web_search_on(self) -> bool:
        return bool(self.key)

    def can_ask(self, item_name: str | None, per_kg: bool) -> bool:
        """Whether any source could know this line. The app only says it is searching when this is true."""
        return self.web_search_on or (per_kg and (item_name or "").lower() in OPEN_PRICES_TAGS)

    def _may_search(self) -> bool:
        with self._lock:
            if self._day != date.today():
                self._day, self._used = date.today(), 0
            if not self.key or self._used >= self.daily_limit:
                return False
            self._used += 1
            return True

    def look_up(self, text: str, place: str, country_code: str, country_name: str, currency: str, near: float,
                item_name: str | None = None, per_kg: bool = False, decimal_sep: str = ".") -> tuple[bool, dict | None]:
        """(asked, range). asked is False when no source could be asked, so the line is tried again another day."""
        asked = False
        tag = OPEN_PRICES_TAGS.get((item_name or "").lower()) if per_kg else None
        if tag:
            ok, found = self._open_prices(tag, country_code, currency)
            asked = asked or ok
            if found:
                return True, found
        if self._may_search():
            ok, pages = self._tavily(f"{text} price in {place}" + (f", {country_name}" if country_name not in place else "")
                                     + f" {currency} {date.today().year}", country_name)
            asked = asked or ok
            found = range_from(pages, currency, near, decimal_sep)
            if found:
                return True, found
        return asked, None

    def look_up_many(self, jobs: list[dict]) -> list[tuple[bool, dict | None]]:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(lambda j: self.look_up(**j), jobs[:MAX_LINES]))

    def _open_prices(self, tag: str, country: str, currency: str) -> tuple[bool, dict | None]:
        try:
            res = self.http.get("https://prices.openfoodfacts.org/api/v1/prices", params={
                "category_tag": tag, "currency": currency, "size": 100, "order_by": "-date"})
            res.raise_for_status()
            items = res.json().get("items", [])
        except (httpx.HTTPError, ValueError) as e:
            log.warning("open prices: %s", type(e).__name__)
            return False, None
        prices = sorted(float(i["price"]) for i in items if i.get("price") and i.get("price_per") == "KILOGRAM"
                        and (i.get("location") or {}).get("osm_address_country_code") == country)
        if len(prices) < 5:
            return True, None
        link = {"source": f"Open Prices ({len(prices)} prices)", "price": round(statistics.median(prices), 2),
                "url": f"https://prices.openfoodfacts.org/categories/{tag}"}
        return True, _range(prices, [link])

    def _tavily(self, query: str, country_name: str) -> tuple[bool, list[dict]]:
        body = {"query": query[:380], "search_depth": "basic", "max_results": 10, "topic": "general"}
        if country_name:
            body["country"] = country_name.lower()
        head = {"Authorization": f"Bearer {self.key}"}
        try:
            res = self.http.post("https://api.tavily.com/search", json=body, headers=head)
            if res.status_code in (400, 422) and "country" in body:  # a country name it does not know
                body.pop("country")
                res = self.http.post("https://api.tavily.com/search", json=body, headers=head)
            res.raise_for_status()
            return True, list(res.json().get("results") or [])
        except (httpx.HTTPError, ValueError) as e:
            log.warning("web search: %s", type(e).__name__)  # never the message: it could hold the request
            return False, []
