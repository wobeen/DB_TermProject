"""v2 추천기 테스트용 합성 DB (실데이터 없음).

시나리오(전부 FW, 시즌 시작 나이 19):
- bt2015 (as_of 2015-07-01): 시즌 2014 코호트 P 100..111 (비교 풀; 결과 창 끝 2018-07-01)
- bt2016 (as_of 2016-07-01): 시즌 2015 코호트 Q 300..305 (결과 창 끝 2019-07-01 > 2018-07-01 → bt2018 의 S2 풀에서 빠져야 함)
- bt2018 (as_of 2018-07-01): 시즌 2017 코호트 C 200..211 (평가 대상)
- w2018  (as_of 2018-01-01): 시즌 2017 부분 집계 C 200..211
시장가치·이적은 as_of 전후로 모두 있다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "bench", ROOT / "bench" / "v2"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from scouting.db import apply_sql, connect  # noqa: E402

BUILT = "2026-01-01 00:00:00"
PS_COLS = ("player_id, season, age, pos_group, main_club_id, league_apps, league_starts, league_minutes, "
           "team_league_games, goals, assists, yellow_cards, red_cards, onpitch_gf, onpitch_ga, clean_sheets, "
           "uefa_minutes, comp_strength_eur")


class World:
    def __init__(self, conn):
        self.conn = conn
        conn.execute("INSERT INTO competition (competition_id, name, type, is_covered) VALUES ('L1','L','domestic_league',1)")
        for cid in (1, 2, 3):
            conn.execute("INSERT INTO club (club_id, name) VALUES (?, ?)", (cid, f"Club {cid}"))
        self.snap = {}

    def snapshot(self, name, as_of):
        cur = self.conn.execute("INSERT INTO snapshot (name, as_of_date, built_at) VALUES (?,?,?)", (name, as_of, BUILT))
        self.snap[name] = cur.lastrowid
        return cur.lastrowid

    def player(self, pid, dob, position="Attack"):
        self.conn.execute("INSERT INTO player (player_id, name, date_of_birth, position) VALUES (?,?,?,?)",
                          (pid, f"P{pid}", dob, position))

    def season_row(self, pid, season, age, minutes, goals, club=1, comp=1e8, uefa=0, partial_snap=None,
                   team_games=34):
        vals = (pid, season, age, "FW", club, 30, min(30, minutes // 90), minutes, team_games, goals, goals // 2,
                1, 0, goals + 5, 10, 0, uefa, comp)
        if partial_snap is None:
            self.conn.execute(f"INSERT INTO player_season ({PS_COLS}) VALUES ({','.join('?' * 18)})", vals)
        else:
            self.conn.execute(f"INSERT INTO player_season_partial (snapshot_id, {PS_COLS}) "
                              f"VALUES (?, {','.join('?' * 18)})", (partial_snap, *vals))

    def val(self, pid, date, eur):
        self.conn.execute("INSERT OR REPLACE INTO player_valuation (player_id, date, market_value_eur) VALUES (?,?,?)",
                          (pid, date, eur))

    def transfer(self, pid, date, fee, mv):
        self.conn.execute("INSERT INTO transfer (player_id, transfer_date, from_club_id, to_club_id, fee_eur, "
                          "market_value_eur) VALUES (?,?,1,2,?,?)", (pid, date, fee, mv))


def build_world(conn) -> World:
    w = World(conn)
    w.snapshot("bt2015", "2015-07-01")
    w.snapshot("bt2016", "2016-07-01")
    w_w = w.snapshot("w2018", "2018-01-01")
    w.snapshot("bt2018", "2018-07-01")
    # 비교 풀 P (시즌 2014, 19세): 결과는 2015-07-01 ~ 2018-07-01 가치로 정해진다
    for i in range(12):
        pid = 100 + i
        w.player(pid, "1995-03-01")
        w.season_row(pid, 2013, 18, 600 + 50 * i, i % 4)
        w.season_row(pid, 2014, 19, 1000 + 120 * i, i, comp=1e8 * (1 + i % 3))
        w.val(pid, "2015-01-01", 1_000_000 * (1 + i))
        w.val(pid, "2016-06-01", 1_000_000 * (1 + (i * 7) % 12) * (2 if i % 2 else 1))
        w.val(pid, "2019-01-01", 99_000_000)   # 창 밖(2018-07-01 이후)
    # bt2016 코호트 Q (시즌 2015, 19세): 결과 창 끝 2019-07-01
    for i in range(6):
        pid = 300 + i
        w.player(pid, "1996-03-01")
        w.season_row(pid, 2015, 19, 1100 + 100 * i, i)
        w.val(pid, "2016-01-01", 2_000_000)
        w.val(pid, "2017-01-01", 3_000_000 * (i + 1))
    # 평가 코호트 C (시즌 2017, 19세)
    for i in range(12):
        pid = 200 + i
        w.player(pid, "1998-03-01")
        w.season_row(pid, 2016, 18, 500 + 80 * i, (i * 5) % 7)
        w.season_row(pid, 2017, 19, 950 + 100 * ((i * 5) % 12), (i * 3) % 9, club=1 + i % 3, uefa=90 * (i % 2),
                     comp=1e8 * (1 + i % 2))
        w.season_row(pid, 2017, 19, 460 + 50 * ((i * 7) % 12), (i * 2) % 5, club=1 + i % 3, partial_snap=w_w,
                     team_games=17)
        w.val(pid, "2016-12-01", 500_000 * (1 + i % 5))
        w.val(pid, "2017-12-01", 400_000 * (1 + (i * 3) % 11))
        w.val(pid, "2018-03-01", 300_000 * (1 + (i * 5) % 12))
        w.transfer(pid, "2016-08-01", 1_000_000 * (i % 3), 800_000)
        w.val(pid, "2019-03-01", 1_000_000 * (1 + (i * 7) % 12))   # 미래
        w.val(pid, "2020-03-01", 2_000_000 * (1 + (i * 5) % 12))   # 미래
    # 미래 시즌(as_of 2018-07-01 에 아직 끝나지 않음) 과 미래 이적
    for i in range(12):
        w.season_row(200 + i, 2018, 20, 3000, 20)
    return w


@pytest.fixture
def world(tmp_path):
    conn = connect(tmp_path / "v2.sqlite")
    apply_sql(conn)
    w = build_world(conn)
    yield w
    conn.close()
