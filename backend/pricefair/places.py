"""Any place in the world: country, state, district, city, town or village.

Place search uses Photon (https://photon.komoot.io), a free search over OpenStreetMap data
(© OpenStreetMap contributors, ODbL). The phone only ever talks to this server; the server asks
Photon and keeps answers in memory for a day, so a popular search is sent once.

A place the person picks travels as a place id that carries its whole chain, for example
    geo:village:IN|Punjab|Sangrur Tahsil|Andheri
and the server turns it into price areas, most general first:
    geo:in -> geo:in/punjab -> geo:in/punjab/sangrur-tahsil -> geo:in/punjab/sangrur-tahsil/andheri
A village with no bills of its own then borrows from its district, state and country (store.estimate).
"""

from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from collections import OrderedDict

import httpx

from . import store

log = logging.getLogger("pricefair.places")
PHOTON = "https://photon.komoot.io"
USER_AGENT = "IsThisPriceFair/0.2 (+https://github.com/jjoker2197-debug/is-this-price-fair)"
PHOTON_LANGS = {"en", "de", "fr"}  # other languages get the local name of each place

SETTLEMENTS = {"city", "town", "village", "hamlet", "isolated_dwelling", "farm", "suburb", "quarter",
               "neighbourhood", "borough", "locality", "municipality"}
INSIDE_A_CITY = {"suburb", "quarter", "neighbourhood", "borough"}
STATES = {"state", "province", "region"}
DISTRICTS = {"county", "district"}
KINDS = SETTLEMENTS | STATES | DISTRICTS | {"country", "place"}

# Price level of a place relative to the area above it (a starting guess until local bills arrive).
ADJUST = {"city": 1.1, "town": 1.0, "village": 0.85, "hamlet": 0.85, "isolated_dwelling": 0.85, "farm": 0.85}

_PART_MAX = 60
_ID_RE = re.compile(r"^geo:([a-z_]+):([A-Z]{2})((?:\|[^|]{1,60}){0,4})$")

# ISO 3166 country -> ISO 4217 currency, for setting the currency when a place is picked.
CURRENCY = dict(item.split(":") for item in """
AD:EUR AE:AED AF:AFN AG:XCD AI:XCD AL:ALL AM:AMD AO:AOA AR:ARS AS:USD AT:EUR AU:AUD AW:AWG AX:EUR AZ:AZN
BA:BAM BB:BBD BD:BDT BE:EUR BF:XOF BG:BGN BH:BHD BI:BIF BJ:XOF BL:EUR BM:BMD BN:BND BO:BOB BQ:USD BR:BRL
BS:BSD BT:BTN BW:BWP BY:BYN BZ:BZD CA:CAD CC:AUD CD:CDF CF:XAF CG:XAF CH:CHF CI:XOF CK:NZD CL:CLP CM:XAF
CN:CNY CO:COP CR:CRC CU:CUP CV:CVE CW:ANG CX:AUD CY:EUR CZ:CZK DE:EUR DJ:DJF DK:DKK DM:XCD DO:DOP DZ:DZD
EC:USD EE:EUR EG:EGP EH:MAD ER:ERN ES:EUR ET:ETB FI:EUR FJ:FJD FK:FKP FM:USD FO:DKK FR:EUR GA:XAF GB:GBP
GD:XCD GE:GEL GF:EUR GG:GBP GH:GHS GI:GIP GL:DKK GM:GMD GN:GNF GP:EUR GQ:XAF GR:EUR GT:GTQ GU:USD GW:XOF
GY:GYD HK:HKD HN:HNL HR:EUR HT:HTG HU:HUF ID:IDR IE:EUR IL:ILS IM:GBP IN:INR IO:USD IQ:IQD IR:IRR IS:ISK
IT:EUR JE:GBP JM:JMD JO:JOD JP:JPY KE:KES KG:KGS KH:KHR KI:AUD KM:KMF KN:XCD KP:KPW KR:KRW KW:KWD KY:KYD
KZ:KZT LA:LAK LB:LBP LC:XCD LI:CHF LK:LKR LR:LRD LS:LSL LT:EUR LU:EUR LV:EUR LY:LYD MA:MAD MC:EUR MD:MDL
ME:EUR MF:EUR MG:MGA MH:USD MK:MKD ML:XOF MM:MMK MN:MNT MO:MOP MP:USD MQ:EUR MR:MRU MS:XCD MT:EUR MU:MUR
MV:MVR MW:MWK MX:MXN MY:MYR MZ:MZN NA:NAD NC:XPF NE:XOF NF:AUD NG:NGN NI:NIO NL:EUR NO:NOK NP:NPR NR:AUD
NU:NZD NZ:NZD OM:OMR PA:PAB PE:PEN PF:XPF PG:PGK PH:PHP PK:PKR PL:PLN PM:EUR PN:NZD PR:USD PS:ILS PT:EUR
PW:USD PY:PYG QA:QAR RE:EUR RO:RON RS:RSD RU:RUB RW:RWF SA:SAR SB:SBD SC:SCR SD:SDG SE:SEK SG:SGD SH:SHP
SI:EUR SJ:NOK SK:EUR SL:SLE SM:EUR SN:XOF SO:SOS SR:SRD SS:SSP ST:STN SV:USD SX:ANG SY:SYP SZ:SZL TC:USD
TD:XAF TF:EUR TG:XOF TH:THB TJ:TJS TK:NZD TL:USD TM:TMT TN:TND TO:TOP TR:TRY TT:TTD TV:AUD TW:TWD TZ:TZS
UA:UAH UG:UGX UM:USD US:USD UY:UYU UZ:UZS VA:EUR VC:XCD VE:VES VG:USD VI:USD VN:VND VU:VUV WF:XPF WS:WST
XK:EUR YE:YER YT:EUR ZA:ZAR ZM:ZMW ZW:ZWG
""".split())


class PlaceSearchUnavailable(RuntimeError):
    pass


def _clean(text: str | None) -> str | None:
    if not text:
        return None
    text = "".join(ch for ch in unicodedata.normalize("NFC", str(text)) if unicodedata.category(ch)[0] != "C")
    text = re.sub(r"\s+", " ", text.replace("|", " ")).strip()[:_PART_MAX].strip()
    return text or None


def _slug(text: str) -> str:
    return re.sub(r"[^\w]+", "-", text.casefold()).strip("-") or "x"


def _dedupe(parts: list[str | None]) -> list[str]:
    out: list[str] = []
    for part in parts:
        part = _clean(part)
        if part and (not out or out[-1].casefold() != part.casefold()):
            out.append(part)
    return out


def make_id(kind: str, country_code: str, parts: list[str]) -> str:
    return f"geo:{kind}:{country_code}" + "".join("|" + p for p in parts)


def from_photon(props: dict) -> dict | None:
    """A place for the app from one Photon result, or None for things that are not places (postcodes, shops)."""
    cc = str(props.get("countrycode") or "").upper()
    if len(cc) != 2 or not cc.isalpha():
        return None
    kind = str(props.get("osm_value") or "")
    name = _clean(props.get("name"))
    country = _clean(props.get("country")) or cc
    state, county, city = props.get("state"), props.get("county"), props.get("city")
    if props.get("osm_key") != "place" or kind not in KINDS or not name:
        return None
    if kind == "country":
        parts, name = [], country
    elif kind in STATES:
        parts = _dedupe([name])
    elif kind in DISTRICTS:
        parts = _dedupe([state, name])
    else:
        parts = _dedupe([state, county, city if kind in INSIDE_A_CITY else None, name])
    if len(parts) > 4:
        parts = parts[:3] + parts[-1:]
    return _place(kind, cc, parts, name, country)


def _place(kind: str, cc: str, parts: list[str], name: str, country: str) -> dict:
    above = [p for p in parts[:-1]][::-1] if kind != "country" else []
    return {
        "id": make_id(kind, cc, parts),
        "name": name,
        "kind": kind,
        "label": ", ".join(above + ([country] if kind != "country" else [])),
        "country_code": cc,
        "currency": CURRENCY.get(cc, "USD"),
    }


def from_reverse(props: dict) -> dict | None:
    """The town or village around a point: Photon's reverse answer is the nearest object, often a building."""
    cc = str(props.get("countrycode") or "").upper()
    if len(cc) != 2 or not cc.isalpha():
        return None
    country = _clean(props.get("country")) or cc
    town = props.get("city") or props.get("locality") or props.get("district")
    if props.get("osm_key") == "place" and props.get("osm_value") in SETTLEMENTS:
        town = props.get("name") or town
    parts = _dedupe([props.get("state"), props.get("county"), town])
    if not parts:
        return _place("country", cc, [], country, country)
    kind = "place" if town else ("county" if props.get("county") else "state")
    return _place(kind, cc, parts, parts[-1], country)


def area_chain(place_id: str) -> list[tuple[str, str, str | None, float]] | None:
    """(area id, name, parent id, price level) from country down to the place, or None for a bad id."""
    m = _ID_RE.match(place_id or "")
    if not m or m.group(1) not in KINDS:
        return None
    kind, cc = m.group(1), m.group(2)
    parts = [p for p in m.group(3).split("|") if p]
    if any(_clean(p) != p for p in parts):
        return None
    chain, parent = [], None
    area = f"geo:{cc.lower()}"
    chain.append((area, cc, None, 1.0))
    for i, part in enumerate(parts):
        parent, area = area, f"{area}/{_slug(part)}"
        last = i == len(parts) - 1
        level = ADJUST.get(kind, 1.0) if last else (1.1 if kind in INSIDE_A_CITY and i == len(parts) - 2 else 1.0)
        chain.append((area, part, parent, level))
    return chain


def ensure_area(conn, place_id: str) -> str | None:
    """Create the price areas for a place id if they are new; the most local area's id, or None if invalid."""
    chain = area_chain(place_id)
    if chain is None:
        return None
    for area, name, parent, level in chain:
        if not store.region_exists(conn, area):
            store.add_region(conn, area, name, parent, level)
    return chain[-1][0]


class PlaceSearch:
    """Asks Photon, with a small in-memory cache. `fetch` can be replaced in tests."""

    def __init__(self, ttl_seconds: int = 86400, max_entries: int = 3000):
        self.ttl, self.max = ttl_seconds, max_entries
        self._cache: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()
        self._lock = threading.Lock()

    def fetch(self, path: str, params: dict) -> dict:
        try:
            r = httpx.get(PHOTON + path, params=params, timeout=8.0, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("place search failed: %s %s", type(exc).__name__, exc)
            raise PlaceSearchUnavailable(str(exc)) from exc

    def _cached(self, key: str, make):
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < self.ttl:
                self._cache.move_to_end(key)
                return hit[1]
        value = make()
        with self._lock:
            self._cache[key] = (now, value)
            while len(self._cache) > self.max:
                self._cache.popitem(last=False)
        return value

    def search(self, query: str, lang: str = "en", limit: int = 12) -> list[dict]:
        query = re.sub(r"\s+", " ", query).strip()[:100]
        lang = lang.split("-")[0].lower()
        photon_lang = lang if lang in PHOTON_LANGS else "default"

        def make():
            data = self.fetch("/api/", {"q": query, "limit": 20, "osm_tag": "place", "lang": photon_lang})
            out, seen = [], set()
            for feature in data.get("features", []):
                place = from_photon(feature.get("properties") or {})
                if place and place["id"] not in seen:
                    seen.add(place["id"])
                    out.append(place)
            return out[:limit]

        return self._cached(f"s|{photon_lang}|{query.casefold()}", make)

    def reverse(self, lat: float, lon: float) -> dict | None:
        lat, lon = round(lat, 2), round(lon, 2)  # about 1 km: enough to find the town, not the house

        def make():
            data = self.fetch("/reverse", {"lat": lat, "lon": lon, "limit": 1})
            for feature in data.get("features", []):
                place = from_reverse(feature.get("properties") or {})
                if place:
                    return [place]
            return []

        found = self._cached(f"r|{lat}|{lon}", make)
        return found[0] if found else None
