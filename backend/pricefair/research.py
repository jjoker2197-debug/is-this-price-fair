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
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from .amounts import parse_amount
from .memory import Memory

log = logging.getLogger(__name__)

MAX_LINES = 8          # lines looked up per bill
PLAUSIBLE = 8.0        # a found price more than 8 times off both the known and the charged price is about something else
MIN_SITES = 2
MONTHLY_SEARCHES = 950  # of the free plan's 1,000: a few are kept back for searches the count missed
# Posts there are copied, undated or adverts, so they do not count as a website that agrees.
SOCIAL = ("instagram.com", "facebook.com", "tiktok.com", "pinterest.com", "youtube.com", "x.com", "twitter.com", "threads.net")
# Products sold as numbered models: an iPhone 15 must not get the price of an iPhone 16 or an iPhone 15 Pro.
_MODEL = re.compile(r"\b(iphone|ipad|note|galaxy|pixel|redmi|realme|oneplus|nord|poco|moto|vivo|oppo|playstation|ps|xbox|windows)"
                    r"\s?((?:[a-z]{1,2}\s?)?\d{1,3}(?:[a-z]\b|\+)?)(?!\d)((?:\s(?:pro|max|plus|ultra|mini|fe|lite|air|slim)\b)*)",
                    re.IGNORECASE)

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


def _priced(text: str, currency: str, decimal_sep: str) -> list[tuple[int, float]]:
    """(where it stands, price) for every price written in this currency."""
    out = []
    for m in _price_pattern(currency).finditer(text):
        number, times = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        value = parse_amount(number.replace(" ", "\u00a0"), decimal_sep)
        if value is not None and value > 0:
            out.append((m.start(), float(value * Decimal(str(_TIMES.get((times or "").lower(), 1))))))
    return out


def prices_in(text: str, currency: str, decimal_sep: str = ".") -> list[float]:
    """Every price written in this currency in a piece of web text."""
    return [price for _, price in _priced(text, currency, decimal_sep)]


def _models(text: str) -> list[tuple[int, str, str]]:
    """(where it stands, series, exact model) for every numbered model named: "iPhone 15 Pro" -> iphone, "15pro"."""
    return [(m.start(), m.group(1).lower(), re.sub(r"\s", "", (m.group(2) + m.group(3)).lower())) for m in _MODEL.finditer(text)]


def _about(item: str, title: str, content: str, currency: str, decimal_sep: str) -> list[float]:
    """The page's prices, and for a numbered model only the ones written next to that exact model."""
    text = f"{title}\n{content}"
    wanted = _models(item)
    if not wanted:
        return prices_in(text, currency, decimal_sep)
    _, series, model = wanted[0]
    named = [(at, m) for at, kind, m in _models(text) if kind == series]
    title_only = {m for _, kind, m in _models(title) if kind == series} == {model}
    out = []
    for at, price in _priced(text, currency, decimal_sep):
        before = [m for where, m in named if at - 300 <= where < at]
        after = [m for where, m in named if at < where <= at + 50]
        if (before[-1] == model) if before else (after[0] == model) if after else title_only:
            out.append(price)
    return out


def range_from(pages: list[dict], currency: str, near: float, decimal_sep: str = ".", item: str = "",
               paid: float | None = None) -> dict | None:
    """A price range from search results [{title, url, content}], or None when too few websites agree.

    Each website counts once, by its middle plausible price, so one long price list cannot outvote the others.
    near is the app's own guess, which may be about the wrong thing, so what was paid also decides what is plausible.
    Most pages give a span ("$35 to $125"), so the range also reaches the usual low and high ends the websites name.
    """
    least, most = min(near, paid or near) / PLAUSIBLE, max(near, paid or near) * PLAUSIBLE
    by_site: dict[str, dict] = {}
    ends: dict[str, tuple[float, float]] = {}
    for page in pages:
        url = str(page.get("url") or "")
        site = urlsplit(url).netloc.removeprefix("www.")
        if not url.startswith("https://") or not site or site in by_site or f".{site}".endswith(tuple(f".{d}" for d in SOCIAL)):
            continue
        found = sorted(p for p in _about(item, str(page.get("title") or ""), str(page.get("content") or ""), currency, decimal_sep)
                       if least <= p <= most)
        if found:
            cut = (len(found) - 1) // 4  # leave out a long list's odd ends
            ends[site] = found[cut], found[-1 - cut]
            by_site[site] = {"source": site, "url": url, "price": round(statistics.median(found), 2)}
    if len(by_site) < MIN_SITES:
        return None
    middle = statistics.median(s["price"] for s in by_site.values())
    kept = [s for s in by_site.values() if middle / 3 <= s["price"] <= middle * 3]  # drop the odd one out
    if len(kept) < MIN_SITES:
        return None
    prices = sorted(s["price"] for s in kept)
    result = _range(prices, sorted(kept, key=lambda s: abs(math.log(s["price"] / middle))))
    lows, highs = zip(*(ends[s["source"]] for s in kept))
    result["low"] = min(result["low"], max(statistics.median(lows), middle / 3))
    result["high"] = max(result["high"], min(statistics.median(highs), middle * 3))
    return result


def _range(prices: list[float], sources: list[dict]) -> dict:
    """The spread of what was found, widened a little because a few prices never show the whole market."""
    low, high = prices[0], prices[-1]
    if len(prices) >= 8:  # enough to leave out the cheapest and dearest tenth
        cut = len(prices) // 10
        low, high = prices[cut], prices[-1 - cut]
    return {"low": low * 0.9, "typical": statistics.median(prices), "high": high * 1.1, "sources": sources[:6]}


class Researcher:
    def __init__(self, key: str | None = None, daily_limit: int | None = None, client: httpx.Client | None = None,
                 memory: Memory | None = None):
        self.key = key if key is not None else os.environ.get("TAVILY_API_KEY", "").strip()
        fixed = os.environ.get("TAVILY_DAILY_LIMIT")
        self.daily_limit = daily_limit if daily_limit is not None else int(fixed) if fixed else None
        self.memory = memory or Memory()
        self.http = client or httpx.Client(timeout=12, headers={"User-Agent": "price-check-app/1.0"})
        self._lock = threading.Lock()
        self._day = date.today()
        self._used_month, self._used = self.memory.searches(self._day)

    @property
    def web_search_on(self) -> bool:
        return bool(self.key)

    def can_ask(self, item_name: str | None, per_kg: bool) -> bool:
        """Whether any source could know this line. The app only says it is searching when this is true."""
        return self.web_search_on or (per_kg and (item_name or "").lower() in OPEN_PRICES_TAGS)

    def _limit(self) -> int:
        """How many searches may be used today.

        The free plan has 1,000 a month. 32 a day never runs out. When the count is remembered, a busy day may use three
        times its even share of what is left, so the month still never runs out.
        """
        if self.daily_limit is not None:
            return self.daily_limit
        if not self.memory.on:
            return 32
        left_at_dawn = max(0, MONTHLY_SEARCHES - (self._used_month - self._used))
        days_left = monthrange(self._day.year, self._day.month)[1] - self._day.day + 1
        return min(left_at_dawn, math.ceil(3 * left_at_dawn / days_left))

    def _may_search(self) -> bool:
        with self._lock:
            today = date.today()
            if self._day != today:
                self._used_month = self._used_month if self._day.month == today.month else 0
                self._day, self._used = today, 0
            if not self.key or self._used >= self._limit():
                return False
            self._used += 1
            self._used_month += 1
        self.memory.count_search(today)
        return True

    @property
    def used_this_month(self) -> int:
        return self._used_month

    def look_up(self, text: str, place: str, country_code: str, country_name: str, currency: str, near: float,
                item_name: str | None = None, per_kg: bool = False, decimal_sep: str = ".",
                paid: float | None = None) -> tuple[bool, dict | None]:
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
            found = range_from(pages, currency, near, decimal_sep, text, paid)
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
        body = {"query": query[:380], "search_depth": "basic", "max_results": 10, "topic": "general",
                "exclude_domains": list(SOCIAL)}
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
