"""The fair price engine (blueprint section 10). Pure maths: no AI, no database.

A fair range is the weighted 25th-50th-75th percentile of recent, trusted prices for one item in
one region, blended with the parent region when local data is thin.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

HALF_LIFE_DAYS = 90.0  # time decay: a 90-day-old price counts half as much as today's
SHRINK_K = 15.0        # with 15 effective local points, local and parent data count equally
CONTRIBUTOR_CAP = 0.05  # one contributor may hold at most 5% of a cell's weight...
CAP_MIN_POINTS = 20     # ...once the cell has enough points for the cap to make sense


@dataclass
class PricePoint:
    price_minor: int
    age_days: float
    trust: float = 1.0      # source trust: 1.0 confirmed bill, 0.6 quote, 0.9 official or survey
    quality: float = 1.0    # data-quality score from fraud checks, 0..1
    contributor: str | None = None


@dataclass
class FairRange:
    low: float
    typical: float
    high: float
    n: int
    n_eff: float
    # How much prices vary: (75th - 25th percentile) / (2 x median). Kept apart from low/high, which may be a
    # wider band for posted prices, so a wider band never lowers the confidence score.
    spread: float | None = None

    def as_minor(self) -> dict:
        return {"low": round(self.low), "typical": round(self.typical), "high": round(self.high)}


def point_weight(p: PricePoint, half_life_days: float = HALF_LIFE_DAYS) -> float:
    decay = math.exp(-math.log(2) / half_life_days * max(p.age_days, 0.0))
    return max(p.trust, 0.0) * decay * max(min(p.quality, 1.0), 0.0)


def weighted_quantile(values: list[float], weights: list[float], q: float) -> float:
    """Weighted quantile with mid-point cumulative weights and linear interpolation."""
    if not values:
        raise ValueError("no values")
    pairs = sorted((v, w) for v, w in zip(values, weights) if w > 0)
    if not pairs:
        raise ValueError("all weights are zero")
    total = sum(w for _, w in pairs)
    cum, running = [], 0.0
    for _, w in pairs:
        cum.append((running + 0.5 * w) / total)
        running += w
    if q <= cum[0]:
        return pairs[0][0]
    if q >= cum[-1]:
        return pairs[-1][0]
    for i in range(1, len(pairs)):
        if q <= cum[i]:
            x0, x1 = cum[i - 1], cum[i]
            v0, v1 = pairs[i - 1][0], pairs[i][0]
            return v0 + (v1 - v0) * (q - x0) / (x1 - x0)
    return pairs[-1][0]


def _apply_contributor_cap(points: list[PricePoint], weights: list[float]) -> list[float]:
    if len(points) < CAP_MIN_POINTS:
        return weights
    total = sum(weights)
    cap = CONTRIBUTOR_CAP * total
    by_contributor: dict[str, float] = {}
    for p, w in zip(points, weights):
        if p.contributor:
            by_contributor[p.contributor] = by_contributor.get(p.contributor, 0.0) + w
    scale = {c: min(1.0, cap / s) for c, s in by_contributor.items() if s > 0}
    return [w * scale.get(p.contributor, 1.0) if p.contributor else w for p, w in zip(points, weights)]


def fair_range(points: list[PricePoint], low_q: float = 0.25, high_q: float = 0.75) -> FairRange | None:
    """Fair band of a cell. Bills people paid use the middle half; prices posted by many shops use a wider band
    (store.estimate passes 0.10-0.90), because every normal shop's own list price should count as fair."""
    if not points:
        return None
    weights = _apply_contributor_cap(points, [point_weight(p) for p in points])
    if sum(weights) <= 0:
        return None
    prices = [float(p.price_minor) for p in points]
    n_eff = sum(weights) ** 2 / sum(w * w for w in weights)  # Kish effective sample size
    q25, q50, q75 = (weighted_quantile(prices, weights, q) for q in (0.25, 0.5, 0.75))
    return FairRange(
        low=weighted_quantile(prices, weights, low_q),
        typical=weighted_quantile(prices, weights, 0.50),
        high=weighted_quantile(prices, weights, high_q),
        n=len(points),
        n_eff=n_eff,
        spread=min(1.0, (q75 - q25) / (2 * q50)) if q50 > 0 else 1.0,
    )


def blend(local: FairRange | None, parent: FairRange | None, adjust: float = 1.0, k: float = SHRINK_K) -> FairRange | None:
    """Pull a thin local range toward the parent region's range (scaled by the regional adjustment)."""
    if parent is None:
        return local
    scaled = FairRange(parent.low * adjust, parent.typical * adjust, parent.high * adjust, parent.n, parent.n_eff,
                       parent.spread)
    if local is None:
        return FairRange(scaled.low, scaled.typical, scaled.high, 0, 0.0, scaled.spread)
    a = local.n_eff / (local.n_eff + k)
    spread = None
    if local.spread is not None and scaled.spread is not None:
        spread = a * local.spread + (1 - a) * scaled.spread
    return FairRange(
        low=a * local.low + (1 - a) * scaled.low,
        typical=a * local.typical + (1 - a) * scaled.typical,
        high=a * local.high + (1 - a) * scaled.high,
        n=local.n,
        n_eff=local.n_eff,
        spread=spread,
    )


def confidence(rng: FairRange, map_confidence: float = 1.0, borrowed_n_eff: float = 0.0) -> int:
    """0-100. Grows with data volume, falls with wide spreads and uncertain item matching.

    borrowed_n_eff lets parent-region data count for a fraction of its weight, so a district with no
    local bills but a well-covered state still gets a modest score instead of zero.
    """
    n_eff = rng.n_eff + 0.4 * borrowed_n_eff  # a village with no bills yet borrows its country's prices at low confidence
    volume = 1 - math.exp(-n_eff / 20)
    if rng.spread is not None:
        spread = rng.spread
    else:
        spread = min(1.0, (rng.high - rng.low) / (2 * rng.typical)) if rng.typical > 0 else 1.0
    return round(100 * volume * (1 - 0.5 * spread) * max(0.0, min(map_confidence, 1.0)))


def confidence_label(score: int) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


NO_VERDICT_BELOW = 25


def line_verdict(paid_minor: int, rng: FairRange) -> str:
    """fair | slightly_high | high | very_high | too_cheap (blueprint section 10.7)."""
    if paid_minor < 0.6 * rng.low:
        return "too_cheap"
    if rng.high <= 0:
        return "unknown"
    r = paid_minor / rng.high
    if r <= 1.0:
        return "fair"
    if r <= 1.25:
        return "slightly_high"
    if r <= 1.6:
        return "high"
    return "very_high"


def bill_verdict(excess_minor: int, bill_total_minor: int) -> str:
    """Money-weighted bill verdict: overpayment above fair-high as a share of the bill."""
    if bill_total_minor <= 0:
        return "unknown"
    share = excess_minor / bill_total_minor
    if share > 0.35:
        return "very_high"
    if share > 0.15:
        return "high"
    if share > 0.05:
        return "slightly_high"
    return "fair"
