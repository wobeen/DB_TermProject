"""v2 검증기: 손계산 지표와 결과 창 제외 규칙."""

from __future__ import annotations

import pytest

import validator as V


def test_precision_at_k():
    ranked = list(range(1, 21))
    assert V.precision_at_k(ranked, {1, 5, 15}) == pytest.approx(0.2)
    assert V.precision_at_k(ranked, {1, 5, 15}, k=5) == pytest.approx(0.4)


def test_average_precision_hand_computed():
    # 정답 순위 1, 3, 6 → (1/1 + 2/3 + 3/6) / 3
    ranked = [10, 20, 30, 40, 50, 60]
    assert V.average_precision(ranked, {10, 30, 60}) == pytest.approx((1 + 2 / 3 + 0.5) / 3)
    assert V.average_precision(ranked, set()) is None


def test_spearman_hand_computed():
    # x 순위 1..5, y 순위 [2,1,4,3,5] → d² 합 = 1+1+1+1+0 = 4 → 1 - 6*4/(5*24) = 0.8
    assert V.spearman([1, 2, 3, 4, 5], [20, 10, 40, 30, 50]) == pytest.approx(0.8)
    # 동점은 평균 순위 (Pearson on ranks)
    assert V.spearman([1, 1, 2], [1, 2, 3]) == pytest.approx(0.8660254, rel=1e-6)
    assert V.spearman([1, 1, 1], [1, 2, 3]) == 0.0


def test_ranking_ties_by_player_id_and_none_last():
    assert V.ranking({3: 1.0, 1: 1.0, 2: None, 4: 2.0}, [1, 2, 3, 4]) == [4, 1, 3, 2]


def test_cohort_metrics_tiny_cohort():
    # 12명. peak 1..12 → 상위 5% 정답은 peak 12 인 선수(12)뿐. 성장 = ln(peak/v0), v0 = 1 이면 ln(peak).
    oc = {}
    for p in range(1, 13):
        oc[p] = {"peak": p, "level_hit": int(p == 12), "log_growth": float(p), "growth_hit": int(p == 12)}
    oc[13] = {"peak": None, "level_hit": None, "log_growth": None, "growth_hit": None}  # 평가 집합 밖
    perfect = {p: float(p) for p in oc}
    m = V.cohort_metrics(oc, perfect, perfect)
    assert m["n_level"] == 12 and m["n_level_pos"] == 1
    assert m["level_ap"] == pytest.approx(1.0) and m["level_p10"] == pytest.approx(0.1)
    assert m["growth_rho"] == pytest.approx(1.0) and m["growth_p10"] == pytest.approx(0.1)
    worst = {p: -float(p) for p in oc}
    m = V.cohort_metrics(oc, worst, worst)
    assert m["level_ap"] == pytest.approx(1 / 12) and m["level_p10"] == 0.0
    assert m["growth_rho"] == pytest.approx(-1.0)


def test_cohort_metrics_skips_small_or_positive_free_cohorts():
    oc = {p: {"peak": p, "level_hit": 0, "log_growth": 0.1 * p, "growth_hit": 0} for p in range(1, 12)}
    m = V.cohort_metrics(oc, {}, {})
    assert m["level_ap"] is None and m["growth_rho"] is not None
    small = {p: {"peak": p, "level_hit": int(p == 5), "log_growth": 0.1 * p, "growth_hit": 0} for p in range(1, 6)}
    m = V.cohort_metrics(small, {}, {})
    assert m["level_ap"] is None and m["growth_rho"] is None


def test_aggregate_means_by_kind():
    rows = [{"kind": "summer", "level_ap": 0.2, "level_p10": 0.1, "growth_rho": None, "growth_p10": 0.0},
            {"kind": "summer", "level_ap": 0.4, "level_p10": 0.3, "growth_rho": 0.5, "growth_p10": 0.2},
            {"kind": "winter", "level_ap": 1.0, "level_p10": 0.5, "growth_rho": -0.1, "growth_p10": 0.4}]
    a = V.aggregate(rows)
    assert a["summer"]["level_ap"] == pytest.approx(0.3) and a["summer"]["growth_rho"] == pytest.approx(0.5)
    assert a["all"]["level_ap"] == pytest.approx(1.6 / 3) and a["all"]["growth_rho_n"] == 2


def test_window_exclusion(world, monkeypatch):
    """as_of+3y > 최대 시장가치 날짜인 스냅샷은 평가 코호트에서 빠진다."""
    monkeypatch.setitem(V.SPLITS, "tiny", {"summer": ("bt2015", "bt2016", "bt2018"), "winter": ("w2018",)})
    # 합성 DB 의 최대 날짜 2020-03-01: bt2015(끝 2018-07-01), bt2016(끝 2019-07-01) 만 완료
    assert V.max_valuation_date(world.conn) == "2020-03-01"
    names = {c["name"] for c in V.cohorts(world.conn, "tiny")}
    assert names == {"bt2015", "bt2016"}
    assert len(V.cohorts(world.conn, "tiny")) == 8
