"""GUI '저평가 유망주' 서비스(prospects.undervalued_prospects / v2_base_points) 테스트 (합성 DB)."""

from __future__ import annotations

import json

import pytest

from scouting.services import prospects as P


def _strip(rows):
    """점수 관련 값만 (사후 결과 제외)."""
    return [{k: v for k, v in r.items() if k != "hindsight"} for r in rows]


def test_final_config_mirrors_file():
    data = json.loads((P.CONFIG_DIR / "final_mv.json").read_text(encoding="utf-8"))
    cfg = P.load_config()
    assert cfg.growth_method == data["growth_method"] == "s2+s3"
    assert cfg.level_method == data["level_method"]
    assert (cfg.k2, cfg.k3, cfg.pool_kinds) == (25, 25, "same")
    assert P.load_config(P.EXPLAIN_CONFIG).s1_fit == "rolling"


@pytest.mark.parametrize("snap", ["bt2018", "bt2015", "w2018"])
@pytest.mark.parametrize("top_n", [5, 20])
def test_order_equals_score_cohort_growth_ranking(world, snap, top_n):
    sid = world.snap[snap]
    rows = P.undervalued_prospects(world.conn, sid, "FW", top_n=top_n)
    growth = P.score_cohort(P.Context(world.conn), sid, "FW", P.load_config())["growth"]
    assert [r["player_id"] for r in rows] == P.rank(growth)[:top_n]
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert [r["score"] for r in rows] == [growth[r["player_id"]] for r in rows]
    for r in rows:
        assert set(r["blocks"]) == set(P.BLOCKS)
        assert r["cohort_n"] == 12
        assert r["name"] == f"P{r['player_id']}"


def test_hindsight_none_when_window_incomplete(world):
    # 최대 시장가치 날짜 2020-03-01 < bt2018 + 3년(2021-07-01)
    rows = P.undervalued_prospects(world.conn, world.snap["bt2018"], "FW")
    assert rows and all(r["hindsight"] is None for r in rows)
    bases = {b["name"]: b for b in P.v2_base_points(world.conn)}
    assert bases["bt2018"]["hindsight"] is False and bases["bt2015"]["hindsight"] is True


def test_hindsight_never_changes_scores(world):
    """bt2015(창 끝 2018-07-01 <= 최대 가치 날짜)는 사후 결과가 붙는다. as_of 이후 가치를 바꾸면 사후 값만 바뀐다."""
    sid, as_of = world.snap["bt2015"], "2015-07-01"
    before = P.undervalued_prospects(world.conn, sid, "FW")
    assert all(r["hindsight"] is not None for r in before)
    p100 = next(r for r in before if r["player_id"] == 100)
    assert p100["hindsight"]["peak_eur"] == 1_000_000 and p100["hindsight"]["multiple"] == pytest.approx(1.0)
    world.conn.execute("UPDATE player_valuation SET market_value_eur = market_value_eur * 13 + 7 WHERE date >= ?",
                       (as_of,))
    after = P.undervalued_prospects(world.conn, sid, "FW")
    assert _strip(after) == _strip(before)
    assert [r["hindsight"] for r in after] != [r["hindsight"] for r in before]


def test_neighbour_outcome_windows_end_before_as_of(world):
    sid = world.snap["bt2018"]
    rows = P.undervalued_prospects(world.conn, sid, "FW")
    pool_ids = set(range(100, 112))                     # bt2015 만 창이 닫혔다(bt2016 은 2019-07-01)
    seen = 0
    for r in rows:
        assert 0 < len(r["neighbours"]) <= P.N_NEIGHBOURS_SHOWN
        for nb in r["neighbours"]:
            assert nb["window_end"] <= "2018-07-01"
            assert nb["as_of"] == "2015-07-01" and nb["player_id"] in pool_ids
            assert nb["multiple"] == pytest.approx(nb["peak_eur"] / nb["value_eur"])
            seen += 1
        assert r["s2_multiple"] is not None
    assert seen
    # S2 평균 배수 = 같은 정의의 이웃 k명 로그 성장 평균 (k=25 > 풀 12 명이라 풀 전체)
    ctx = P.Context(world.conn)
    pool = P.neighbour_pool(ctx, sid, "FW", kinds="same", need_outcome=True)
    s2 = P.s2_scores(ctx.feats(sid)["FW"], pool, 25)["growth"]
    for r in rows:
        assert r["s2_log_growth"] == pytest.approx(s2[r["player_id"]])


def test_base_points_require_usable_cohort(world):
    # 부분 집계가 없는 겨울 스냅샷과 7/1·1/1 이 아닌 스냅샷은 목록에서 빠진다
    world.snapshot("w2016", "2016-01-01")
    world.snapshot("current", "2018-07-07")
    names = [b["name"] for b in P.v2_base_points(world.conn)]
    assert names == ["bt2018", "w2018", "bt2016", "bt2015"]


def test_empty_cohort_and_bad_position(world):
    assert P.undervalued_prospects(world.conn, world.snap["bt2018"], "GK") == []
    with pytest.raises(ValueError):
        P.undervalued_prospects(world.conn, world.snap["bt2018"], "XX")
