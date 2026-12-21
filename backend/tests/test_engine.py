import math
from datetime import date

import pytest

from pricefair import engine, store
from pricefair.engine import FairRange, PricePoint


def test_weighted_quantile_equal_weights_matches_midpoints():
    values = [100, 200, 300, 400]
    w = [1, 1, 1, 1]
    assert engine.weighted_quantile(values, w, 0.5) == pytest.approx(250)
    assert engine.weighted_quantile(values, w, 0.0) == 100
    assert engine.weighted_quantile(values, w, 1.0) == 400


def test_weighted_quantile_single_point():
    assert engine.weighted_quantile([500], [1], 0.25) == 500


def test_heavier_weight_pulls_the_median():
    assert engine.weighted_quantile([100, 1000], [9, 1], 0.5) < 400


def test_time_decay_half_life():
    fresh = engine.point_weight(PricePoint(100, age_days=0))
    old = engine.point_weight(PricePoint(100, age_days=90))
    assert old == pytest.approx(fresh / 2)


def test_fair_range_and_kish_n_eff():
    pts = [PricePoint(p, 0) for p in (400, 450, 500, 550, 600)]
    r = engine.fair_range(pts)
    assert r.typical == pytest.approx(500)
    assert r.low < r.typical < r.high
    assert r.n_eff == pytest.approx(5)


def test_contributor_cap_limits_one_flooding_account():
    honest = [PricePoint(500, 0, contributor=f"u{i}") for i in range(20)]
    flood = [PricePoint(5000, 0, contributor="spammer") for _ in range(20)]
    r = engine.fair_range(honest + flood)
    assert r.typical < 600  # without the cap the median would sit in the flood


def test_blend_shrinks_thin_local_data_toward_parent():
    local = FairRange(1000, 1000, 1000, n=1, n_eff=1)
    parent = FairRange(400, 500, 600, n=100, n_eff=100)
    b = engine.blend(local, parent, adjust=1.0, k=15)
    assert 500 < b.typical < 600  # mostly the parent: 1/16 local
    assert engine.blend(None, parent, adjust=0.8).typical == pytest.approx(400)


def test_confidence_grows_with_data_and_falls_with_spread():
    tight_small = FairRange(95, 100, 105, 5, 5)
    tight_big = FairRange(95, 100, 105, 60, 60)
    wide_big = FairRange(50, 100, 200, 60, 60)
    assert engine.confidence(tight_big) > engine.confidence(tight_small)
    assert engine.confidence(tight_big) > engine.confidence(wide_big)
    assert engine.confidence(tight_big, map_confidence=0.5) == pytest.approx(engine.confidence(tight_big) / 2, abs=1)


@pytest.mark.parametrize(
    "paid,expected",
    [(250, "too_cheap"), (500, "fair"), (600, "fair"), (700, "slightly_high"), (900, "high"), (1000, "very_high")],
)
def test_line_verdicts(paid, expected):
    assert engine.line_verdict(paid, FairRange(450, 520, 600, 30, 30)) == expected


def test_bill_verdict_thresholds():
    assert engine.bill_verdict(0, 1000) == "fair"
    assert engine.bill_verdict(100, 1000) == "slightly_high"
    assert engine.bill_verdict(200, 1000) == "high"
    assert engine.bill_verdict(400, 1000) == "very_high"


def test_estimate_walks_region_chain():
    conn = store.connect(":memory:")
    store.add_region(conn, "c", "Country")
    store.add_region(conn, "s", "State", "c")
    store.add_region(conn, "v", "Village", "s", adjust=0.5)
    today = date(2027, 1, 1)
    for p in (1000, 1100, 1200, 900, 1000) * 6:  # 30 points at state level
        store.add_point(conn, item_code="X", region_id="s", price_minor=p, currency="INR", source_type="survey", observed_on=today)
    est = store.estimate(conn, "X", "v", "INR", today=today)
    assert est.local_n == 0
    assert est.range.typical == pytest.approx(500, rel=0.05)  # state price x village adjustment 0.5
    assert est.borrowed_n_eff > 20
    assert store.estimate(conn, "X", "v", "USD", today=today) is None  # other currency: no data


def test_old_points_outside_window_are_ignored():
    conn = store.connect(":memory:")
    store.add_region(conn, "r", "Region")
    store.add_point(conn, item_code="X", region_id="r", price_minor=100, currency="INR", source_type="survey",
                    observed_on=date(2026, 1, 1))
    assert store.estimate(conn, "X", "r", "INR", today=date(2027, 1, 1)) is None
