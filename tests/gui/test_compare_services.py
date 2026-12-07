from datetime import date

import pytest

from scouting.services import compare, players
from tests.gui.career_synth import add_app, add_game, add_val


def _one(conn, pid):
    (item,) = compare.compare_players(conn, [pid])
    return item


def test_order_is_preserved_and_unknown_ids_are_skipped(career_conn):
    items = compare.compare_players(career_conn, [302, 999_999, 301, 303])
    assert [i["player_id"] for i in items] == [302, 301, 303]          # 없는 id 는 예외 없이 건너뛴다
    assert [i["name"] for i in items] == ["Other Guy", "Career Guy", "Never Played"]
    assert compare.compare_players(career_conn, [301, 302])[0]["player_id"] == 301
    assert compare.compare_players(career_conn, []) == []


def test_summary_totals_equal_league_career_seasons(career_conn):
    for pid in (301, 302, 303):
        s = _one(career_conn, pid)["summary"]
        subs = [r for r in players.career_seasons(career_conn, pid, league_only=True) if r["is_subtotal"]]
        assert s["league_seasons"] == len(subs)
        assert s["league_apps"] == sum(r["apps"] for r in subs)
        assert s["league_minutes"] == sum(r["minutes"] for r in subs)
        assert s["league_goals"] == sum(r["goals"] for r in subs)
        assert s["league_assists"] == sum(r["assists"] for r in subs)
    s = _one(career_conn, 301)["summary"]
    # 2023 Alpha 리그 2경기(120분, 2골 2도움) + 2024 Beta 1경기(80분, 1골). CL·월드컵은 리그가 아니라 빠진다.
    assert (s["league_seasons"], s["league_apps"], s["league_minutes"], s["league_goals"], s["league_assists"]) \
        == (2, 3, 200, 3, 2)
    assert s["ga_per90"] == pytest.approx(5 * 90 / 200)
    assert s["age"] == 25 and s["date_of_birth"] == "2000-01-01"          # 기준일(마지막 경기일 2025-06-01) 만 나이
    assert (s["current_club"], s["current_value_eur"]) == ("Alpha FC", 12_000_000)
    assert (s["position"], s["sub_position"], s["pos_group"], s["nationality"]) \
        == ("Attack", "Centre-Forward", "FW", "Korea, South")
    assert s["transfers"] == 3 and s["max_fee_eur"] == 5_000_000          # 기준일 이후(예정) 이적 2천만은 빠진다
    empty = _one(career_conn, 303)["summary"]
    assert (empty["league_seasons"], empty["league_minutes"], empty["ga_per90"], empty["u21_minutes"]) == (0, 0, None, 0)
    assert empty["peak_value_eur"] is None and empty["max_fee_eur"] is None and empty["transfers"] == 1


def test_by_age_rows_are_consistent_with_career_seasons(career_conn):
    # 2019/20 시즌(시즌 시작 2019-07-01 에 만 19세): Gamma 70분 1골 + Alpha 20분 1도움 -> 21세 전 출전 90분
    add_game(career_conn, 6, "GB1", 2019, "2019-09-01", home=3, away=2)
    add_game(career_conn, 7, "GB1", 2019, "2020-02-01")
    add_app(career_conn, 6, 301, 3, "GB1", "2019-09-01", 70, goals=1)
    add_app(career_conn, 7, 301, 1, "GB1", "2020-02-01", 20, assists=1)
    career_conn.commit()
    item = _one(career_conn, 301)
    seasons = players.career_seasons(career_conn, 301, league_only=True)
    subs = {r["season"]: r for r in seasons if r["is_subtotal"]}
    rows = item["by_age"]
    assert [(r["season"], r["age"]) for r in rows] == [(2019, 19), (2023, 23), (2024, 24)]
    for r in rows:
        sub = subs[r["season"]]
        assert (r["apps"], r["minutes"], r["goals"], r["assists"]) == (sub["apps"], sub["minutes"], sub["goals"],
                                                                      sub["assists"])
        assert r["ga"] == sub["goals"] + sub["assists"]
        details = [d for d in seasons if not d["is_subtotal"] and d["season"] == r["season"]]
        assert r["club_name"] == max(details, key=lambda d: d["minutes"])["club_name"]
        assert sorted(r["clubs"]) == sorted(d["club_name"] for d in details)
    assert rows[0]["clubs"] == ["Gamma SC", "Alpha FC"]                        # 출전 시간 순
    assert item["summary"]["u21_minutes"] == 90
    assert item["summary"]["league_minutes"] == sum(r["minutes"] for r in rows)


def test_peak_equals_max_valuation_and_series_ages(career_conn):
    add_val(career_conn, 301, "2024-01-01", 12_000_000)       # 같은 최고값이 두 번: 처음 닿은 날이 최고 시점
    career_conn.commit()
    item = _one(career_conn, 301)
    history = players.valuation_history(career_conn, 301)
    s = item["summary"]
    assert s["peak_value_eur"] == max(v["market_value_eur"] for v in history)
    assert (s["peak_date"], s["peak_age"]) == ("2024-01-01", 24)
    series = item["valuations"]
    assert [v["date"] for v in series] == [v["date"] for v in history]
    assert [v["value_eur"] for v in series] == [v["market_value_eur"] for v in history]
    assert series[0]["age"] == pytest.approx(23.0, abs=0.01) and series[0]["club_name"] == "Alpha FC"
    assert _one(career_conn, 303)["valuations"] == []


def test_cutoff_argument_and_age_rules(career_conn):
    assert _one(career_conn, 301)["summary"]["age"] == \
        compare.compare_players(career_conn, [301], cutoff="2025-06-01")[0]["summary"]["age"] == 25
    assert compare.compare_players(career_conn, [301], cutoff="2024-12-31")[0]["summary"]["age"] == 24
    assert compare.full_years(date(2000, 7, 12), date(2018, 7, 1)) == 17       # 생일 전
    assert compare.full_years(date(2000, 1, 1), date(2025, 1, 1)) == 25        # 생일 당일
    assert compare.season_age(date(2000, 7, 12), 2018) == 17 and compare.season_age(date(2000, 6, 30), 2018) == 18
    assert compare.full_years(None, date(2025, 1, 1)) is None
