"""겨울 스냅샷의 진행 중 시즌 부분 집계 player_season_partial (CONTRACT §3.3)."""

from __future__ import annotations

from pipeline import derive

AS_OF = "2020-01-01"


def _fixture(b):
    """2019/20 시즌: as_of 전 2경기(하나는 12-31 경계), as_of 당일 1경기, 이후 1경기 + 이후 UEFA 1경기."""
    for pid in (1, 2):
        b.player(pid, dob="2000-03-01")
    b.game(1, home=1, away=2, hg=1, ag=0, season=2019, date="2019-09-01")
    b.game(2, home=2, away=1, hg=0, ag=0, season=2019, date="2019-12-31")
    b.game(3, home=1, away=3, hg=2, ag=0, season=2019, date=AS_OF)          # 당일 = 미포함
    b.game(4, home=3, away=1, hg=0, ag=3, season=2019, date="2020-03-01")
    b.game(5, home=1, away=4, hg=1, ag=0, season=2019, comp="CL", date="2020-02-20")
    for gid in (1, 2, 3, 4):
        b.app(gid, 1, 1, 90)
        b.lineup(gid, 1, 1, 1)
    b.app(5, 1, 1, 90)
    b.goal(1, 10, 1, player=1)
    b.app(1, 2, 1, 30)
    b.lineup(1, 2, 1, 0)
    b.sub(1, 60, 1, out_pid=None, in_pid=2)
    b.goal(4, 50, 1, player=1)


def _partial(conn, sid):
    return [tuple(r) for r in conn.execute(
        "SELECT * FROM player_season_partial WHERE snapshot_id = ? ORDER BY player_id, season", (sid,))]


def test_partial_counts_only_games_before_as_of(conn, b):
    _fixture(b)
    derive.build_player_season(conn, [2019])
    sid = derive.create_snapshot(conn, "w2020", AS_OF)
    rep = derive.build_snapshot(conn, sid)
    assert rep["partial"] == 2
    p1 = conn.execute("SELECT * FROM player_season_partial WHERE snapshot_id = ? AND player_id = 1",
                      (sid,)).fetchone()
    assert p1["season"] == 2019 and p1["age"] == 19
    assert (p1["league_apps"], p1["league_minutes"], p1["goals"]) == (2, 180, 0)
    assert p1["team_league_games"] == 2 and p1["uefa_minutes"] == 0
    assert (p1["onpitch_gf"], p1["onpitch_ga"], p1["clean_sheets"]) == (1, 0, 2)
    # 같은 시즌의 완료 행은 미래 경기를 포함한다(그래서 겨울 스냅샷은 읽으면 안 된다)
    full = b.ps(1, 2019)
    assert full["league_minutes"] == 360 and full["uefa_minutes"] == 90 and full["team_league_games"] == 4
    # 뷰: 완료 시즌 없음 + 부분 2행
    rows = conn.execute("SELECT player_id, is_partial FROM v_player_season_asof_all WHERE snapshot_id = ? "
                        "ORDER BY player_id", (sid,)).fetchall()
    assert [tuple(r) for r in rows] == [(1, 1), (2, 1)]


def test_partial_ignores_changes_after_as_of(conn, b):
    """as_of 이후 날짜의 출전·이벤트를 바꿔도 부분 집계는 그대로다(누수 검사)."""
    _fixture(b)
    derive.build_player_season(conn, [2019])
    sid = derive.create_snapshot(conn, "w2020", AS_OF)
    derive.build_snapshot(conn, sid)
    before = _partial(conn, sid)
    assert before
    conn.execute("UPDATE appearance SET minutes_played = 45, goals = 3, yellow_cards = 1 "
                 "WHERE game_id IN (3, 4, 5) AND player_id = 1")
    b.app(4, 2, 1, 90)                                   # 이후 경기에 새 출전
    b.lineup(4, 2, 1, 1)
    b.goal(4, 80, 3)                                     # 이후 경기의 실점
    b.red(3, 70, 1, 1)                                   # as_of 당일 경기의 퇴장
    b.game(6, home=1, away=5, season=2019, date="2020-05-01")  # 이후 경기 추가
    b.app(6, 1, 1, 90)
    derive.build_player_season(conn, [2019])
    derive.build_snapshot(conn, sid)
    assert _partial(conn, sid) == before
    assert b.ps(1, 2019)["league_minutes"] == 90 * 2 + 45 * 2 + 90   # 완료 행은 바뀐다


def test_summer_snapshot_has_no_partial_rows(conn, b):
    _fixture(b)
    derive.build_player_season(conn, [2019])
    sid = derive.create_snapshot(conn, "bt2020", "2020-07-01")
    assert derive.build_snapshot(conn, sid)["partial"] == 0
    assert _partial(conn, sid) == []
    rows = conn.execute("SELECT is_partial FROM v_player_season_asof_all WHERE snapshot_id = ?", (sid,)).fetchall()
    assert [r[0] for r in rows] == [0, 0]


def test_partial_season_rule():
    assert derive.partial_season("2020-01-01") == 2019
    assert derive.partial_season("2020-07-01") is None
    assert derive.partial_season("2026-07-07") == 2026


def test_ensure_partial_schema_creates_missing_objects(conn):
    conn.execute("DROP VIEW v_player_season_asof_all")
    conn.execute("DROP TABLE player_season_partial")
    assert derive.ensure_partial_schema(conn) is True
    assert derive.ensure_partial_schema(conn) is False
    conn.execute("SELECT * FROM v_player_season_asof_all").fetchall()
