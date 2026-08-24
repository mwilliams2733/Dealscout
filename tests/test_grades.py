"""Momentum grading — the A-F curve must stay centred on the watchlist.

These are property tests, not arithmetic tests. The bug they exist to catch
(shipped until 2026-08-23) was not a wrong formula but a wrong *baseline*:
add_grades() compared the daily/weekly/monthly blend against the mean of the
weekly column alone. Nothing crashed and grades still ordered correctly
relative to each other — only the A-F cutoffs sat in the wrong place, shifted
by the weekly-vs-monthly spread, which is identical for every row.

So asserting "AAPL gets a B" would not have caught it. What catches it is
asserting that the grade distribution stays centred when the input
distribution is symmetric, and that it *stays* centred when weekly and
monthly diverge.
"""
from __future__ import annotations

import pandas as pd
import pytest

from data import add_grades, momentum_grade, momentum_score


def _frame(daily, weekly, monthly) -> pd.DataFrame:
    return pd.DataFrame({
        "ticker": [f"T{i}" for i in range(len(daily))],
        "daily_pct": daily,
        "weekly_pct": weekly,
        "monthly_pct": monthly,
    })


def _symmetric_frame(n=41, daily_mu=0.0, weekly_mu=0.0, monthly_mu=0.0, spread=6.0):
    """A watchlist whose returns are symmetric about the given means.

    Deterministic (evenly spaced, not random) so a failure is reproducible.
    """
    steps = [(i / (n - 1) - 0.5) * 2 for i in range(n)]  # -1 .. +1
    return _frame(
        [daily_mu + s * spread * 0.3 for s in steps],
        [weekly_mu + s * spread for s in steps],
        [monthly_mu + s * spread * 1.5 for s in steps],
    )


def test_median_ticker_grades_c_in_a_flat_market():
    """The middle of a symmetric watchlist is by definition average → C."""
    out = add_grades(_symmetric_frame())
    middle = out.iloc[len(out) // 2]
    assert middle["grade"] == "C"


def test_grade_distribution_is_centred_when_market_is_down():
    """A uniformly falling market must not inflate grades.

    This is the regression guard. Under the old weekly-only baseline, these
    inputs (the live 2026-08-23 aggregates: -0.25% daily, -8.18% weekly,
    -4.88% monthly) graded ~half the watchlist A or B while every holding was
    down, because the blend mean sat ~3.2pts above the weekly mean.
    """
    out = add_grades(_symmetric_frame(daily_mu=-0.25, weekly_mu=-8.18, monthly_mu=-4.88))
    counts = out["grade"].value_counts()
    top = counts.get("A", 0) + counts.get("B", 0)
    bottom = counts.get("D", 0) + counts.get("F", 0)
    # Symmetric input → the two tails must be comparable. Not exactly equal:
    # the C band is [-2, +3), centred on +0.5 rather than 0, so a symmetric
    # input leans slightly toward the lower grades by construction. That is a
    # property of the chosen thresholds, not of the baseline. The tolerance
    # below is wide enough to absorb it and still an order of magnitude
    # tighter than the old behaviour, which produced 23 top vs 5 bottom here.
    assert abs(top - bottom) <= 4, f"grades skewed: {counts.to_dict()}"


@pytest.mark.parametrize(
    "weekly_mu,monthly_mu",
    [(0.0, 0.0), (-8.0, -5.0), (5.0, -10.0), (-12.0, 3.0), (20.0, 20.0)],
)
def test_grade_centre_is_invariant_to_the_weekly_monthly_spread(weekly_mu, monthly_mu):
    """Shifting weekly and monthly independently must not move the curve.

    The old baseline failed every case where weekly_mu != monthly_mu: the
    offset between the blend mean and the weekly mean leaked straight into
    `relative`. Directly pins the unit mismatch.
    """
    out = add_grades(_symmetric_frame(weekly_mu=weekly_mu, monthly_mu=monthly_mu))
    assert out.iloc[len(out) // 2]["grade"] == "C"


def test_add_grades_baseline_equals_mean_of_blend():
    """The baseline must be the mean blend — derived, not re-implemented.

    Recomputes what the portfolio average *should* be, then checks each row's
    grade against momentum_grade() called with it. If add_grades() ever goes
    back to averaging a single column, these disagree.
    """
    df = _symmetric_frame(weekly_mu=-8.18, monthly_mu=-4.88)
    out = add_grades(df)
    expected_avg = df.apply(
        lambda r: momentum_score(r["daily_pct"], r["weekly_pct"], r["monthly_pct"]),
        axis=1,
    ).mean()
    for _, row in out.iterrows():
        assert row["grade"] == momentum_grade(
            row["daily_pct"], row["weekly_pct"], row["monthly_pct"], expected_avg
        )


def test_relative_ordering_is_preserved():
    """Stronger momentum never grades worse than weaker momentum."""
    out = add_grades(_symmetric_frame())
    scores = out.apply(
        lambda r: momentum_score(r["daily_pct"], r["weekly_pct"], r["monthly_pct"]),
        axis=1,
    )
    order = {g: i for i, g in enumerate("FDCBA")}
    ranks = [order[g] for g in out["grade"]]
    assert ranks == sorted(ranks), "grade order does not follow momentum order"
    assert scores.is_monotonic_increasing


def test_missing_legs_grade_as_dash():
    out = add_grades(_frame([1.0, float("nan")], [2.0, 2.0], [3.0, 3.0]))
    assert out.iloc[1]["grade"] == "—"


def test_empty_frame_is_returned_untouched():
    empty = pd.DataFrame(columns=["ticker", "daily_pct", "weekly_pct", "monthly_pct"])
    assert add_grades(empty).empty


def test_single_ticker_grades_c():
    """One ticker is its own baseline → relative 0 → C."""
    out = add_grades(_frame([1.0], [2.0], [3.0]))
    assert out.iloc[0]["grade"] == "C"
