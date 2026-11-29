"""v2 추천기: 누수(as_of 이후 데이터 불변), S2 이웃 창 규칙, 결정성."""

from __future__ import annotations

import pytest

from scouting.services import prospects as P

CFGS = {
    "s1": P.Config(level_method="s1", growth_method="s1",
                   w_level={"time": 0.2, "stage": 0.3, "output": 0.2, "value": 0.3, "momentum": 0.1, "youth": 0.1},
                   w_growth={"time": 0.1, "stage": 0.1, "output": 0.2, "value": -0.2, "momentum": 0.2,
                             "youth": 0.2}),
    "s2": P.Config(level_method="s2", growth_method="s2", k2=3),
    "s3": P.Config(level_method="s1+s2", growth_method="s3", k2=3, k3=3,
                   w_level={"value": 1.0}, w_growth={}),
    "s3all": P.Config(level_method="s2", growth_method="s1+s3", k2=4, k3=4, pool_kinds="all",
                      w_level={}, w_growth={"output": 1.0}),
}


def _state(conn, sid):
    """스냅샷 sid 의 신호 전체 + 모든 설정의 점수 (새 캐시로 계산)."""
    ctx = P.Context(conn)
    feats = {pos: [{k: v for k, v in r.items()} for r in recs] for pos, recs in ctx.feats(sid).items()}
    scores = {name: P.score_cohort(ctx, sid, "FW", cfg) for name, cfg in CFGS.items()}
    return feats, scores


def _mutate_future(w, as_of):
    c = w.conn
    c.execute("UPDATE player_valuation SET market_value_eur = market_value_eur * 7 + 1 WHERE date >= ?", (as_of,))
    for pid in list(range(100, 112)) + list(range(200, 212)):
        w.val(pid, as_of, 123_456_789)                          # as_of 당일 = 미포함이어야 함
        w.val(pid, "2025-05-05", 5)
        w.transfer(pid, as_of, 9e9, 1.0)
        w.transfer(pid, "2024-01-01", 1.0, 9e9)
    # 이후 시즌 출전(완료되지 않은 시즌의 행)을 바꾼다
    c.execute("UPDATE player_season SET league_minutes = 99, goals = 0 WHERE season >= 2018")


@pytest.mark.parametrize("snap", ["bt2018", "w2018"])
def test_future_data_does_not_change_features_or_scores(world, snap):
    sid = world.snap[snap]
    as_of = world.conn.execute("SELECT as_of_date FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]
    before = _state(world.conn, sid)
    assert len(before[0]["FW"]) == 12
    _mutate_future(world, as_of)
    after = _state(world.conn, sid)
    assert after == before


def test_winter_features_ignore_completed_row_of_running_season(world):
    """겨울 기준점은 부분 집계만 쓴다: 같은 시즌 완료 행(미래 경기 포함)을 바꿔도 불변."""
    sid = world.snap["w2018"]
    before = _state(world.conn, sid)
    world.conn.execute("UPDATE player_season SET league_minutes = 3000, goals = 30 WHERE season = 2017")
    assert _state(world.conn, sid) == before


def test_features_see_past_data(world):
    """반대로 as_of 이전 데이터를 바꾸면 신호가 바뀐다(검사가 둔감하지 않다는 확인)."""
    sid = world.snap["bt2018"]
    before = _state(world.conn, sid)
    world.conn.execute("UPDATE player_valuation SET market_value_eur = 77 WHERE player_id = 203 AND date = '2018-03-01'")
    assert _state(world.conn, sid)[0] != before[0]


def test_s2_pool_respects_outcome_window(world):
    """S2 이웃: 결과 창 끝(as_of'+3y) <= as_of 인 기준점만. bt2015(끝 2018-07-01)는 포함, bt2016(끝 2019-07-01)은 제외."""
    ctx = P.Context(world.conn)
    pool = P.neighbour_pool(ctx, world.snap["bt2018"], "FW", kinds="same", need_outcome=True)
    assert {p["snapshot_id"] for p in pool} == {world.snap["bt2015"]}
    assert {p["player_id"] for p in pool} == set(range(100, 112))
    # 이웃 결과는 창 [2015-07-01, 2018-07-01) 의 가치만 쓴다(2019-01-01 의 99M 은 안 보임)
    assert max(p["outcome"]["peak"] for p in pool) < 99_000_000
    # S3 풀은 결과가 필요 없으므로 as_of' < as_of 인 bt2016 도 쓴다
    pool3 = P.neighbour_pool(ctx, world.snap["bt2018"], "FW", kinds="same", need_outcome=False)
    assert {p["snapshot_id"] for p in pool3} == {world.snap["bt2015"], world.snap["bt2016"]}
    # 겨울 w2018: 같은 종류 풀이 없다 → S2 점수 없음(-inf), all 이면 bt2015 결과 창 끝 2018-07-01 > 2018-01-01 이라 역시 없음
    assert P.neighbour_pool(ctx, world.snap["w2018"], "FW", kinds="all", need_outcome=True) == []


def test_s2_scores_change_only_with_in_window_neighbour_values(world):
    sid = world.snap["bt2018"]
    base = _state(world.conn, sid)[1]["s2"]
    # bt2016 코호트(창 미완료)의 가치를 바꿔도 불변
    world.conn.execute("UPDATE player_valuation SET market_value_eur = 1 WHERE player_id BETWEEN 300 AND 305")
    assert _state(world.conn, sid)[1]["s2"] == base
    # bt2015 풀의 창 안 가치를 바꾸면 바뀐다
    world.conn.execute("UPDATE player_valuation SET market_value_eur = 500000000 WHERE player_id = 100 "
                       "AND date = '2016-06-01'")
    assert _state(world.conn, sid)[1]["s2"] != base


def test_cohort_outcomes_refuses_open_window(world):
    with pytest.raises(ValueError):
        P.cohort_outcomes(world.conn, "2016-07-01", [300], visible_before="2018-07-01")


def test_cohort_outcomes_hand_computed(world):
    oc = P.cohort_outcomes(world.conn, "2015-07-01", list(range(100, 112)), visible_before="2018-07-01")
    # peak = 2016-06-01 값 (2015-01-01 은 창 이전, 2019 는 창 이후)
    peaks = {p: o["peak"] for p, o in oc.items()}
    assert peaks[100] == 1_000_000 and peaks[101] == 1_000_000 * 8 * 2
    top = max(peaks.values())
    # 12명이면 단독 최고도 1/12 = 8.3% > 5% → 수준 정답 없음. 성장 상위 10%(1/12 <= 10%)는 단독 최고 1명.
    assert not any(o["level_hit"] for o in oc.values())
    g = {p: o["log_growth"] for p, o in oc.items()}
    assert [p for p, o in oc.items() if o["growth_hit"]] == [max(g, key=g.get)]
    assert top == 24_000_000
    assert oc[100]["log_growth"] == pytest.approx(0.0)


def test_deterministic_rankings(world):
    sid = world.snap["bt2018"]
    a, b = _state(world.conn, sid), _state(world.conn, sid)
    assert a == b
    for name in CFGS:
        for t in ("level", "growth"):
            assert P.rank(a[1][name][t]) == P.rank(b[1][name][t])


def test_rank_tie_break_by_player_id():
    assert P.rank({5: 1.0, 3: 1.0, 9: 2.0, 1: 0.5}) == [9, 3, 5, 1]


def test_percentile_and_spearman():
    assert P.percentile({1: 10, 2: 20, 3: 20, 4: None}) == {1: 0.0, 2: 0.75, 3: 0.75, 4: 0.5}
    assert P.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert P.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)


def test_fit_weights_clips_negative():
    rows = [({"a": x, "b": -x}, float(x)) for x in range(10)]
    assert P.fit_s1_weights(rows) == {"a": pytest.approx(1.0), "b": 0.0}
    assert P.fit_s1_weights(rows, allow_negative=("b",))["b"] == pytest.approx(-1.0)


def test_rolling_s1_fit_ignores_bases_with_open_window(world):
    """S1 rolling origin: as_of A 의 보정은 결과 창 끝 <= A 인 기준점만 쓴다.

    bt2018(A = 2018-07-01): bt2015(끝 2018-07-01)는 포함, bt2016(끝 2019-07-01)은 제외(fit_max_as_of 안이어도).
    """
    cfg = P.Config(level_method="s1", growth_method="s1", s1_fit="rolling", fit_max_as_of="2017-07-01")
    A = "2018-07-01"
    ctx = P.Context(world.conn)
    assert [s["name"] for s in P.s1_fit_bases(ctx, A, cfg.fit_max_as_of)] == ["bt2015"]
    # 열린 창의 기준점을 억지로 넣으면 결과 읽기가 거부된다
    bt2016 = [s for s in ctx.snapshots() if s["name"] == "bt2016"]
    with pytest.raises(ValueError):
        P.s1_training_rows(ctx, bt2016, A)

    def weights_and_scores():
        c = P.Context(world.conn)
        return P.rolling_s1_weights(c, A, cfg), P.score_cohort(c, world.snap["bt2018"], "FW", cfg)

    base = weights_and_scores()
    assert any(v != 0 for v in base[0][1].values())   # growth 가중치가 실제로 보정됨
    # bt2016 코호트의 결과(창 안 가치)를 바꿔도 불변
    world.conn.execute("UPDATE player_valuation SET market_value_eur = market_value_eur * 13 + 7 "
                       "WHERE player_id BETWEEN 300 AND 305")
    world.conn.execute("INSERT INTO player_valuation (player_id, date, market_value_eur) VALUES (300, '2019-06-01', 900000000)")
    assert weights_and_scores() == base
    # bt2015 기준점의 창 안 결과를 바꾸면 가중치가 바뀐다(검사가 둔감하지 않음)
    world.conn.execute("UPDATE player_valuation SET market_value_eur = 1000 * (player_id - 99) * (player_id - 99) "
                       "WHERE player_id BETWEEN 100 AND 111 AND date = '2016-06-01'")
    assert weights_and_scores()[0] != base[0]
