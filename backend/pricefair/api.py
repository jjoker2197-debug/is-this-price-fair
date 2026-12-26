"""HTTP API for the app (blueprint section 14). Run with:  uvicorn pricefair.api:app --reload"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import StringConstraints, BaseModel, Field

from . import engine, store
from .checker import CheckRequest, check_bill, guess_theme
from .explain import Explainer
from .guide import keep_fx_fresh, load_guide
from .i18n import Translations
from .places import CURRENCY, PlaceSearch, PlaceSearchUnavailable, ensure_area, make_id, place_words
from .persist import Persist
from .memory import Memory, SharedMemory
from .research import MAX_LINES, Researcher
from .seed import seed_all
from .taxonomy import Catalogue, subcategory_hints

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class StructuredLine(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    qty: float | None = Field(default=1, gt=0, le=100000)
    unit_price_minor: int | None = Field(default=None, ge=0)
    line_total_minor: int | None = Field(default=None, ge=0)
    line_kind: Literal["part", "labour", "fee", "consumable"] | None = None


class CheckIn(BaseModel):
    region_id: str = Field(min_length=1, max_length=320)  # a demo region or a place id (geo:...)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    rows: list[str] = Field(default_factory=list, max_length=300)
    lines: list[StructuredLine] = Field(default_factory=list, max_length=300)
    category: str | None = Field(default=None, max_length=64)
    decimal_sep: Literal[".", ","] = "."
    quality_tier: Literal["Q1", "Q2", "Q3", "Q4", "Q5", "unknown"] = "unknown"
    contribute: bool = False
    device_id: str | None = Field(default=None, max_length=128)
    language: str = Field(default="en", pattern=r"^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$")
    # The person's answers to "which one is it?": line number -> kind of item, e.g. {"4": "electronics.phone"}.
    line_categories: dict[int, Annotated[str, StringConstraints(pattern=r"^[a-z_]+\.[a-z_]+$", max_length=64)]] = Field(
        default_factory=dict, max_length=300)


class ThemeIn(BaseModel):
    rows: list[Annotated[str, StringConstraints(max_length=500)]] = Field(min_length=1, max_length=60)


class OutcomeIn(BaseModel):
    final_paid_minor: int | None = Field(default=None, ge=0)
    satisfaction: int | None = Field(default=None, ge=1, le=5)
    paid_as_quoted: bool = False
    # "I paid this, share these prices": the person's clear yes to adding this bill's prices (no photo, no name).
    share: bool = False
    device_id: str | None = Field(default=None, max_length=64)


def create_app(db_path: str | None = None, demo: bool | None = None, place_search: PlaceSearch | None = None,
               persist: Persist | None = None, researcher: Researcher | None = None,
               memory: Memory | None = None) -> FastAPI:
    db_path = db_path or os.environ.get("PRICEFAIR_DB", str(Path(__file__).resolve().parent.parent / "pricefair.db"))
    demo = demo if demo is not None else os.environ.get("PRICEFAIR_SEED_DEMO", "1") == "1"

    conn = store.connect(db_path)
    lock = threading.Lock()  # one SQLite connection shared by request threads
    catalogue = Catalogue.load(DATA_DIR / "catalogue.csv", DATA_DIR / "synonyms.csv")
    guide = load_guide(DATA_DIR / "world_guide.txt")
    catalogue.add([item for item, _, _, _ in guide])
    catalogue.percent = {item.code: (low, high) for item, low, high, _ in guide if item.unit == "percent"}
    translations = Translations(DATA_DIR / "i18n")
    explainer = Explainer(DATA_DIR, translations)
    places = place_search or PlaceSearch()
    seeded = seed_all(conn, DATA_DIR, demo=demo)  # real prices, price levels and demo placeholders
    memory = memory or Memory(os.environ.get("REDIS_URL"))
    # Shared prices go to an outside database when there is one, else to the free store next to the server.
    keeper = persist or Persist(os.environ.get("DATABASE_URL"))
    if not keeper.on and persist is None:
        keeper = SharedMemory(memory)
    reloaded = keeper.load_into(conn)  # prices people shared before the last restart

    remembered = memory.load_into(conn)  # prices found online before the server went to sleep
    research = researcher or Researcher(memory=memory)

    def new_rates(rates: dict[str, float]) -> None:
        with lock:
            store.set_fx(conn, rates)
            conn.commit()

    if os.environ.get("PRICEFAIR_FX", "1") == "1" and db_path != ":memory:":
        keep_fx_fresh(new_rates)

    app = FastAPI(title="Is This Price Fair? API", version="1.0.0")
    # The iPhone web app runs on another address (GitHub Pages) and calls this API from the browser.
    # No cookies or logins are used, so any site may call it; PRICEFAIR_CORS can narrow this down.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in os.environ.get("PRICEFAIR_CORS", "*").split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "demo_data": demo, "real_prices": seeded["published"] > 0,
                "countries_estimated": seeded["price_levels"], "shared_prices_kept": keeper.on,
                "shared_prices": reloaded, "items": len(catalogue.items), "web_search": research.web_search_on,
                "found_prices_kept": memory.on, "found_prices_reloaded": remembered, "searches_this_month": research.used_this_month}

    @app.get("/v1/languages")
    def languages() -> list[dict]:
        """Languages the server can answer in. Any other language gets English."""
        return translations.available()

    @app.get("/v1/regions")
    def regions() -> list[dict]:
        with lock:
            return [dict(r) for r in conn.execute("SELECT id, parent_id, name, adjust FROM regions ORDER BY id")]

    @app.get("/v1/places")
    def place_search(q: str = Query(min_length=2, max_length=100), lang: str = Query(default="en", max_length=16)) -> list[dict]:
        """Countries, states, districts, cities, towns and villages anywhere in the world (OpenStreetMap)."""
        try:
            return places.search(q, lang)
        except PlaceSearchUnavailable:
            raise HTTPException(503, detail="Place search is not available right now. Try again soon.")

    @app.get("/v1/places/near")
    def place_near(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)) -> dict:
        """The town or village around a point. The point is rounded to about 1 km and never stored."""
        try:
            found = places.reverse(lat, lon)
        except PlaceSearchUnavailable:
            raise HTTPException(503, detail="Place search is not available right now. Try again soon.")
        if not found:
            raise HTTPException(404, detail="No town or village found here.")
        return found

    @app.get("/v1/countries/{code}")
    def country(code: str) -> dict:
        """The place id and currency for a whole country, used as the starting place before one is picked."""
        cc = code.upper()
        if cc not in CURRENCY:
            raise HTTPException(404, detail="Unknown country code.")
        return {"id": make_id("country", cc, []), "country_code": cc, "currency": CURRENCY[cc]}

    @app.get("/v1/items")
    def items(category: str | None = None) -> list[dict]:
        pool = catalogue.candidates(category) if category else catalogue.items
        return [{"item_code": i.code, "category": i.category, "subcategory": i.subcategory,
                 "name_en": i.name_en, "unit": i.unit, "line_kind": i.line_kind} for i in pool]

    def request_for(body: CheckIn) -> CheckRequest:
        """The checked place and options of a request. Call with the lock held."""
        region_id = body.region_id
        if region_id.startswith("geo:"):
            region_id = ensure_area(conn, region_id)
            if region_id is None:
                raise HTTPException(422, detail="That place could not be read. Pick it again.")
        elif not store.region_exists(conn, region_id):
            raise HTTPException(404, detail=f"Unknown region '{region_id}'.")
        return CheckRequest(
            region_id=region_id, currency=body.currency, rows=[r[:500] for r in body.rows],
            lines=[ln.model_dump() for ln in body.lines], category=body.category,
            decimal_sep=body.decimal_sep, quality_tier=body.quality_tier,
            contribute=body.contribute, device_id=body.device_id, language=body.language,
            line_categories=dict(body.line_categories),
        )

    def run_check(req: CheckRequest) -> dict:
        store.forget_old_pending(conn)
        result = check_bill(conn, catalogue, explainer, req)
        keeper.save(store.points_of_check(conn, result["check_id"]))  # only when sharing is on
        result["web_search"] = research.web_search_on
        for ln in result["lines"]:
            if ln.get("search"):
                ln["search"]["online"] = research.can_ask(ln["search"]["item"], ln["search"]["per_kg"])
        return result

    @app.post("/v1/check")
    def check(body: CheckIn) -> dict:
        if not body.rows and not body.lines:
            raise HTTPException(422, detail="Send either rows (OCR text) or lines (structured).")
        with lock:
            return run_check(request_for(body))

    @app.post("/v1/theme")
    def theme(body: ThemeIn) -> dict:
        """What kind of bill these rows look like, so the app can change its look while someone is typing."""
        return {"theme": guess_theme(catalogue, body.rows)}

    @app.post("/v1/research")
    def research_bill(body: CheckIn) -> dict:
        """The same check, after looking up on the internet the lines that only have an estimate, or nothing."""
        if not body.rows and not body.lines:
            raise HTTPException(422, detail="Send either rows (OCR text) or lines (structured).")
        with lock:
            req = request_for(body)
            # Prices are shared, if at all, by the first check; this one must not add them again.
            req.contribute = False
            first = run_check(req)
        if not req.region_id.startswith("geo:"):
            return first
        place, country, country_name = place_words(body.region_id)
        lines = [ln for ln in first["lines"] if (ln.get("search") or {}).get("online") and not ln.get("searched")]
        # Lines with no answer first, then rough ones, then estimates; the dearest first within each.
        order = {"rough": 1, "estimate": 2}
        lines.sort(key=lambda ln: (order.get((ln["basis"] or {}).get("kind"), 0), -ln["line_total_minor"]))
        lines = lines[:MAX_LINES]
        jobs = [{"text": ln["search"]["text"], "place": place, "country_code": country, "country_name": country_name,
                 "currency": body.currency, "near": (ln["search"]["near_minor"] or ln["search"]["paid_minor"]) / 100,
                 "paid": ln["search"]["paid_minor"] / 100, "item_name": ln["search"]["item"], "per_kg": ln["search"]["per_kg"], "decimal_sep": body.decimal_sep}
                for ln in lines]
        answers = research.look_up_many(jobs) if jobs else []  # outside the lock: other people's checks go on
        found, kept = 0, []
        with lock:
            for ln, (asked, price) in zip(lines, answers):
                if asked:
                    kept.append(store.save_live(conn, ln["search"]["key"], country, body.currency, price))
                    found += price is not None
            conn.commit()
            result = run_check(req) if found else first
        memory.save(kept)
        result["researched"] = {"asked": sum(1 for a, _ in answers if a), "found": found}
        return result

    @app.post("/v1/checks/{check_id}/outcome")
    def outcome(check_id: str, body: OutcomeIn) -> dict:
        with lock:
            if store.get_check(conn, check_id) is None:
                raise HTTPException(404, detail="Unknown check.")
            store.save_outcome(conn, check_id, body.final_paid_minor, body.satisfaction)
            upgraded = store.confirm_quote_points(conn, check_id) if body.paid_as_quoted else 0
            if upgraded:
                keeper.confirm(check_id, store.SOURCE_TRUST["user_bill_confirmed"])
            shared = []
            if body.paid_as_quoted and body.share and body.device_id:
                shared = store.share_paid(conn, check_id, store.hash_contributor(body.device_id))
                keeper.save(shared)
            conn.commit()
        return {"ok": True, "confirmed_points": upgraded + len(shared), "shared": len(shared)}

    @app.get("/v1/prices/search")
    def price_search(
        q: str = Query(min_length=2, max_length=120), region_id: str = Query(max_length=64),
        currency: str = Query(pattern=r"^[A-Z]{3}$"), category: str | None = None,
        language: str = Query(default="en", max_length=35),
    ) -> dict:
        device, leaning = subcategory_hints(q)
        match = catalogue.match(q, category, prefer=leaning or None, restrict=device or None)
        if match is None:
            raise HTTPException(404, detail="No matching item.")
        with lock:
            if not store.region_exists(conn, region_id):
                raise HTTPException(404, detail=f"Unknown region '{region_id}'.")
            est = store.estimate(conn, match.item.code, region_id, currency)
            sources = store.refs(conn, match.item.code, est.country) if est and est.kind in ("real", "estimate") else []
        result = {"item_code": match.item.code, "name_en": match.item.name_en,
                  "name": match.item.display_name(translations.resolve(language)), "unit": match.item.unit,
                  "map_confidence": match.confidence, "fair": None, "confidence": 0}
        if est:
            score = engine.confidence(est.range, match.confidence, est.borrowed_n_eff)
            result["confidence"] = score
            result["confidence_label"] = engine.confidence_label(score)
            if score >= engine.NO_VERDICT_BELOW:
                result["fair"] = est.range.as_minor()
                result["basis"] = {"kind": est.kind, "sources": sources}
        return result

    return app


app = create_app() if os.environ.get("PRICEFAIR_NO_AUTOCREATE") != "1" else None
