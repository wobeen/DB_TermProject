"""선수 비교(GUI '선수 비교' 탭)용 읽기 전용 서비스.

새 SQL 은 없다. players.py 의 player_card / valuation_history / career_seasons / transfer_history 를 선수마다
한 번씩 부르고(선수당 인덱스 조회 몇 번), 비교에 필요한 요약·시장가치 시리즈·나이별 행을 파이썬에서 만든다.

나이 규칙
- 요약의 나이(age): 데이터 기준일(마지막 경기일, data_cutoff()['game']) 기준 만 나이.
- 시장가치 시리즈의 age: 평가일 기준 나이(소수, 일 / 365.2425). 최고 가치의 peak_age 는 그날의 만 나이.
- 나이별 행과 '21세 전 리그 출전 시간': 시즌 시작일(7/1) 기준 만 나이. 시즌 기록(career_seasons)이 시즌 단위라서
  저평가 유망주 탭과 같은 '시즌 시작 기준'을 쓴다. 21세 전 = 시즌 시작 나이 21 미만인 시즌.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from scouting.services import players

U21_AGE = 21
DAYS_PER_YEAR = 365.2425


def _day(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def full_years(dob: date | None, day: date | None) -> int | None:
    """day 시점의 만 나이 (생일 당일부터 한 살 더)."""
    if dob is None or day is None:
        return None
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def season_age(dob: date | None, season: int) -> int | None:
    """시즌(시작 연도) 시작일 7/1 의 만 나이."""
    return full_years(dob, date(int(season), 7, 1))


def compare_players(conn: sqlite3.Connection, player_ids, *, cutoff: str | None = None) -> list[dict]:
    """선수 여러 명의 비교 자료. 입력 순서를 지키고, 없는 player_id 는 건너뛴다(예외 없음).

    cutoff: 데이터 기준일(마지막 경기일). None 이면 data_cutoff() 로 읽는다. GUI 는 시작할 때 읽은 값을 넘긴다.

    선수마다 {player_id, name, summary, valuations, by_age}:
    - summary: 포지션·국적·생년월일·기준일 나이·현재 구단·현재/최고 가치·최고 가치 날짜와 그때 나이,
      리그(국내 1부, career_seasons(league_only=True)) 시즌 수·출전·분·골·도움·90분당 공격포인트,
      21세 전 리그 출전 시간, 기준일까지의 이적 수와 최고 이적료.
    - valuations: [{date, age, value_eur, club_name}] 날짜 오름차순.
    - by_age: 리그 기록이 있는 시즌마다 {age, season, club_id, club_name, clubs, apps, minutes, goals, assists, ga}
      (나이 오름차순, clubs 는 그 시즌 리그 출전 구단을 출전 시간 순으로).
    """
    cutoff = cutoff or players.data_cutoff(conn)["game"]
    out: list[dict] = []
    for pid in player_ids:
        card = players.player_card(conn, int(pid))
        if card is None:
            continue
        out.append(_compare_one(conn, card, cutoff))
    return out


def _compare_one(conn: sqlite3.Connection, card: dict, cutoff: str | None) -> dict:
    pid = card["player_id"]
    dob = _day(card["date_of_birth"])

    valuations = []
    for v in players.valuation_history(conn, pid):
        day = _day(v["date"])
        age = (day - dob).days / DAYS_PER_YEAR if dob and day else None
        valuations.append({"date": v["date"], "age": age, "value_eur": v["market_value_eur"],
                           "club_name": v["club_name"]})
    peak = None
    if valuations:
        top = max(v["value_eur"] for v in valuations)
        peak = next(v for v in valuations if v["value_eur"] == top)       # 처음 그 값에 닿은 날

    by_age = []
    seasons = players.career_seasons(conn, pid, league_only=True)
    for sub in (r for r in seasons if r["is_subtotal"]):
        clubs = [r for r in seasons if not r["is_subtotal"] and r["season"] == sub["season"]]
        clubs.sort(key=lambda r: -(r["minutes"] or 0))                     # 정렬은 안정적: 같은 분이면 원래 순서
        by_age.append({
            "age": season_age(dob, sub["season"]), "season": sub["season"],
            "club_id": clubs[0]["club_id"] if clubs else None,
            "club_name": clubs[0]["club_name"] if clubs else None,
            "clubs": [r["club_name"] for r in clubs],
            "apps": sub["apps"], "minutes": sub["minutes"] or 0, "goals": sub["goals"] or 0,
            "assists": sub["assists"] or 0, "ga": (sub["goals"] or 0) + (sub["assists"] or 0),
        })
    by_age.sort(key=lambda r: r["season"])

    minutes = sum(r["minutes"] for r in by_age)
    goals = sum(r["goals"] for r in by_age)
    assists = sum(r["assists"] for r in by_age)
    transfers = [t for t in players.transfer_history(conn, pid, cutoff=cutoff) if not t["upcoming"]]
    fees = [t["fee_eur"] for t in transfers if t["fee_eur"] is not None]

    summary = {
        "position": card["position"], "sub_position": card["sub_position"], "pos_group": card["pos_group"],
        "nationality": card["country_of_citizenship"],
        "date_of_birth": card["date_of_birth"],
        "age": full_years(dob, _day(cutoff)),
        "current_club": card["current_club_name"],
        "current_value_eur": card["latest_value_eur"],
        "peak_value_eur": peak["value_eur"] if peak else None,
        "peak_date": peak["date"] if peak else None,
        "peak_age": full_years(dob, _day(peak["date"])) if peak else None,
        "league_seasons": len(by_age),
        "league_apps": sum(r["apps"] for r in by_age),
        "league_minutes": minutes,
        "league_goals": goals,
        "league_assists": assists,
        "ga_per90": (goals + assists) * 90 / minutes if minutes else None,
        "u21_minutes": sum(r["minutes"] for r in by_age if r["age"] < U21_AGE) if dob else None,
        "transfers": len(transfers),
        "max_fee_eur": max(fees) if fees else None,
    }
    return {"player_id": pid, "name": card["name"], "summary": summary, "valuations": valuations,
            "by_age": by_age}
