"""유망주 추천기 v2 (CONTRACT §4.5): 신호 추출 + 점수 3종(S1 가중 순위 합, S2 궤적 k-NN, S3 저평가).

읽기 전용이다. 스냅샷 기준 데이터는 *_asof 뷰, snapshot_id 키 테이블, 날짜 < as_of 인
player_valuation / transfer 로만 읽는다. 값은 전부 ? / named 파라미터로 바인딩한다.
ML 라이브러리는 쓰지 않는다(SQL로 선택·집계, Python 표준 라이브러리로 순위·평균만 계산).

용어
- 기준점(base): 스냅샷 하나의 U21 코호트 한 명. 여름(as_of 7/1)은 마지막 완료 시즌 s, 리그 900분 이상.
  겨울(as_of 1/1)은 진행 중 시즌 s 의 부분 집계(player_season_partial), 리그 450분 이상. 둘 다 시즌 시작 나이 21세 이하.
- 결과(outcome): as_of 부터 3년 [as_of, as_of+3y) 의 최고 시장가치. 수준 = 코호트 상위 5%, 성장 = ln(최고/당시 가치).
  결과는 S2 이웃(과거 선수)에만 쓰며 cohort_outcomes 가 창 끝 <= visible_before 를 강제한다(누수 차단).
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

POS_GROUPS = ("GK", "DF", "MF", "FW")
MAX_AGE = 21
SUMMER_MIN_MINUTES, WINTER_MIN_MINUTES = 900, 450
OUTCOME_YEARS = 3
LEVEL_TOP = 0.05    # 수준 정답: 3년 내 최고 가치가 코호트 상위 5% (bench/golden.py 와 같다)
GROWTH_TOP = 0.10   # 성장 P@10 정답: 로그 성장률이 코호트 상위 10%

# 출력 지표가 아닌 metric_weight 항목(출전·무대 신호로 따로 쓴다)
_NON_OUTPUT = ("minutes_share", "start_rate", "comp_strength", "uefa_minutes")

# 신호 블록(S1). 블록 값 = 소속 신호의 코호트 내 백분위 평균. 블록 수 6 x 목표 2 = 가중치 12개.
BLOCKS: dict[str, tuple[str, ...]] = {
    "time": ("ms", "sr", "d_ms", "n900_prior", "ms_age_pct"),
    "stage": ("comp", "uefa", "club"),
    "output": ("output",),
    "value": ("logv",),
    "momentum": ("slope12", "premium"),
    "youth": ("youth",),
}
# S2 궤적 벡터(최근 3시즌 출전 비율, 2시즌 리그 수준, 기록, 시장가치) / S3 성과 벡터(시장 신호 제외)
S2_VECTOR = ("ms", "ms_prev1", "ms_prev2", "comp", "comp_prev1", "output", "logv")
S3_VECTOR = ("ms", "ms_prev1", "comp", "output", "uefa", "club")


# ---------------------------------------------------------------- 스냅샷 정보
def plus_years(day: str, years: int) -> str:
    return f"{int(day[:4]) + years}{day[4:]}"


def snapshot_info(conn: sqlite3.Connection, snapshot_id: int) -> dict:
    """{snapshot_id, name, as_of, kind('summer'|'winter'), season, partial, min_minutes}."""
    row = conn.execute("SELECT snapshot_id, name, as_of_date FROM snapshot WHERE snapshot_id = ?",
                       (snapshot_id,)).fetchone()
    if row is None:
        raise ValueError(f"snapshot_id={snapshot_id} 없음")
    as_of = row["as_of_date"]
    year, mmdd = int(as_of[:4]), as_of[5:]
    if mmdd == "07-01":
        kind, season, partial, mm = "summer", year - 1, 0, SUMMER_MIN_MINUTES
    elif mmdd == "01-01":
        kind, season, partial, mm = "winter", year - 1, 1, WINTER_MIN_MINUTES
    else:
        raise ValueError(f"v2 는 7/1(여름)·1/1(겨울) 스냅샷만 지원한다: {as_of}")
    return {"snapshot_id": snapshot_id, "name": row["name"], "as_of": as_of, "kind": kind, "season": season,
            "partial": partial, "min_minutes": mm}


# ---------------------------------------------------------------- 신호 추출 (SQL)
# 기준 행: 여름은 완료 시즌(is_partial=0), 겨울은 부분 집계(is_partial=1). v_player_season_asof_all 이
# 스냅샷 as_of 로 거른 행만 보여 준다. 이전 시즌은 v_player_season_asof(완료 시즌)만 읽는다.
FEATURE_SQL = """
WITH base AS (
    SELECT b.player_id, b.season, b.age, b.pos_group, b.main_club_id, b.league_apps, b.league_starts,
           b.league_minutes, b.team_league_games, b.goals, b.assists, b.yellow_cards, b.red_cards,
           b.onpitch_gf, b.onpitch_ga, b.clean_sheets, b.uefa_minutes, b.comp_strength_eur
    FROM v_player_season_asof_all b
    WHERE b.snapshot_id = :snap AND b.season = :s AND b.is_partial = :partial
      AND b.league_minutes >= :min_minutes AND b.age <= :max_age
),
hist AS (
    SELECT h.player_id, h.season, h.league_minutes, h.team_league_games, h.comp_strength_eur
    FROM v_player_season_asof h
    WHERE h.snapshot_id = :snap AND h.season < :s AND h.player_id IN (SELECT player_id FROM base)
),
mates AS (  -- 같은 시즌(같은 집계 방식) 주 소속 구단 선수 전원(나이 무관)의 as_of 직전 가치
    SELECT t.main_club_id AS club_id,
           (SELECT v.market_value_eur FROM player_valuation v
             WHERE v.player_id = t.player_id AND v.date < :as_of ORDER BY v.date DESC LIMIT 1) AS val
    FROM v_player_season_asof_all t
    WHERE t.snapshot_id = :snap AND t.season = :s AND t.is_partial = :partial
      AND t.main_club_id IN (SELECT main_club_id FROM base)
),
club AS (
    SELECT club_id, AVG(val) AS club_mean FROM mates WHERE val IS NOT NULL GROUP BY club_id
)
SELECT b.*,
       (julianday(:as_of) - julianday(p.date_of_birth)) / 365.25 AS age_asof,
       (SELECT h.league_minutes * 1.0 / (h.team_league_games * 90.0) FROM hist h
         WHERE h.player_id = b.player_id AND h.season = :s - 1) AS ms_prev1_raw,
       (SELECT h.league_minutes * 1.0 / (h.team_league_games * 90.0) FROM hist h
         WHERE h.player_id = b.player_id AND h.season = :s - 2) AS ms_prev2_raw,
       (SELECT h.comp_strength_eur FROM hist h WHERE h.player_id = b.player_id AND h.season = :s - 1) AS comp_prev1_eur,
       (SELECT COUNT(*) FROM hist h WHERE h.player_id = b.player_id AND h.league_minutes >= 900) AS n900_prior,
       (SELECT v.market_value_eur FROM player_valuation v
         WHERE v.player_id = b.player_id AND v.date < :as_of ORDER BY v.date DESC LIMIT 1) AS v0,
       (SELECT v.market_value_eur FROM player_valuation v
         WHERE v.player_id = b.player_id AND v.date < :as_of_m12 ORDER BY v.date DESC LIMIT 1) AS v_m12,
       (SELECT CASE WHEN t.fee_eur IS NOT NULL AND t.market_value_eur > 0 THEN t.fee_eur / t.market_value_eur END
          FROM transfer t WHERE t.player_id = b.player_id AND t.transfer_date < :as_of
         ORDER BY t.transfer_date DESC, t.transfer_id DESC LIMIT 1) AS premium_raw,
       c.club_mean
FROM base b
JOIN player p ON p.player_id = b.player_id
LEFT JOIN club c ON c.club_id = b.main_club_id
ORDER BY b.pos_group, b.player_id
"""

_PER90 = {
    "goals_per90": lambda r: r["goals"] * 90.0 / r["league_minutes"],
    "assists_per90": lambda r: r["assists"] * 90.0 / r["league_minutes"],
    "ga_per90": lambda r: (r["goals"] + r["assists"]) * 90.0 / r["league_minutes"],
    "onpitch_gd_per90": lambda r: (r["onpitch_gf"] - r["onpitch_ga"]) * 90.0 / r["league_minutes"],
    "onpitch_ga_per90": lambda r: r["onpitch_ga"] * 90.0 / r["league_minutes"],
    "clean_sheet_rate": lambda r: r["clean_sheets"] / r["league_starts"] if r["league_starts"] > 0 else None,
    "cards_per90": lambda r: (r["yellow_cards"] + 3 * r["red_cards"]) * 90.0 / r["league_minutes"],
}


def _log10(x):
    return math.log10(x) if x is not None and x > 0 else None


def _output_weights(conn) -> dict[str, list[tuple[str, float, int]]]:
    """포지션군별 출력 지표 [(metric_code, weight, higher_is_better)] (metric_weight 에서 출전·무대 지표 제외)."""
    out: dict[str, list] = {p: [] for p in POS_GROUPS}
    for r in conn.execute(
            "SELECT w.pos_group, w.metric_code, w.weight, m.higher_is_better FROM metric_weight w "
            "JOIN metric m ON m.metric_code = w.metric_code ORDER BY w.pos_group, w.metric_code"):
        if r["metric_code"] not in _NON_OUTPUT and r["metric_code"] in _PER90:
            out[r["pos_group"]].append((r["metric_code"], r["weight"], r["higher_is_better"]))
    return out


def cohort_features(conn: sqlite3.Connection, snapshot_id: int, *, max_age: int = MAX_AGE) -> dict[str, list[dict]]:
    """스냅샷의 포지션군별 코호트 신호 {pos: [record, ...]} (player_id 오름차순).

    record 의 원시 신호: ms, sr, d_ms, n900_prior, comp, uefa, club, output, logv, slope12, premium, youth,
    ms_prev1, ms_prev2, comp_prev1. 그리고 코호트 내 백분위 pct[신호], 블록 값 block[블록].
    """
    info = snapshot_info(conn, snapshot_id)
    as_of = info["as_of"]
    rows = conn.execute(FEATURE_SQL, {
        "snap": snapshot_id, "s": info["season"], "partial": info["partial"], "min_minutes": info["min_minutes"],
        "max_age": max_age, "as_of": as_of, "as_of_m12": plus_years(as_of, -1)}).fetchall()
    ow = _output_weights(conn)
    by: dict[str, list[dict]] = {p: [] for p in POS_GROUPS}
    for r in rows:
        tg = r["team_league_games"]
        ms = min(1.0, r["league_minutes"] / (tg * 90.0))
        ms1 = min(1.0, r["ms_prev1_raw"]) if r["ms_prev1_raw"] is not None else 0.0
        ms2 = min(1.0, r["ms_prev2_raw"]) if r["ms_prev2_raw"] is not None else 0.0
        v0, v12 = r["v0"], r["v_m12"]
        rec = {
            "player_id": r["player_id"], "pos_group": r["pos_group"], "age": r["age"],
            "snapshot_id": snapshot_id, "as_of": as_of, "kind": info["kind"], "season": info["season"],
            "ms": ms, "sr": min(1.0, r["league_starts"] / tg), "d_ms": ms - ms1, "ms_prev1": ms1, "ms_prev2": ms2,
            "n900_prior": r["n900_prior"], "comp": _log10(r["comp_strength_eur"] + 1),
            "comp_prev1": _log10((r["comp_prev1_eur"] or 0) + 1) or 0.0,
            "uefa": math.log1p(r["uefa_minutes"]), "club": _log10(r["club_mean"]),
            "v0": v0, "logv": _log10(v0),
            "slope12": math.log(v0 / v12) if v0 and v12 else None,
            "premium": r["premium_raw"], "youth": -r["age_asof"],
            "_per90": {m: f(r) for m, f in _PER90.items()},
        }
        by[r["pos_group"]].append(rec)
    for pos, recs in by.items():
        _add_output(recs, ow[pos])
        _add_age_pct(recs)
        _add_percentiles(recs)
    return by


def _add_output(recs: list[dict], weights: list[tuple[str, float, int]]) -> None:
    """포지션별 per90 지표를 코호트 안에서 z-score(모표준편차)로 바꿔 가중 평균한다. 낮을수록 좋은 지표는 부호를 뒤집는다."""
    stats = {}
    for m, _, _ in weights:
        xs = [r["_per90"][m] for r in recs if r["_per90"][m] is not None]
        if len(xs) >= 2:
            mu = sum(xs) / len(xs)
            sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / len(xs))
            stats[m] = (mu, sd)
    for r in recs:
        num = den = 0.0
        for m, w, hib in weights:
            x = r["_per90"][m]
            if x is None or m not in stats or stats[m][1] <= 1e-12:
                continue
            z = (x - stats[m][0]) / stats[m][1]
            num += w * (z if hib else -z)
            den += w
        r["output"] = num / den if den > 0 else None
        del r["_per90"]


def _add_age_pct(recs: list[dict]) -> None:
    """나이 보정 출전 비율: 같은 (나이, 포지션군) 코호트 안의 출전 비율 백분위."""
    ages: dict[int, dict[int, float]] = {}
    for r in recs:
        ages.setdefault(r["age"], {})[r["player_id"]] = r["ms"]
    pct = {}
    for vals in ages.values():
        pct.update(percentile(vals))
    for r in recs:
        r["ms_age_pct"] = pct[r["player_id"]]


SIGNALS = ("ms", "sr", "d_ms", "n900_prior", "ms_age_pct", "comp", "uefa", "club", "output", "logv", "slope12",
           "premium", "youth", "ms_prev1", "ms_prev2", "comp_prev1")


def _add_percentiles(recs: list[dict]) -> None:
    pcts = {s: percentile({r["player_id"]: r[s] for r in recs}) for s in SIGNALS}
    for r in recs:
        r["pct"] = {s: pcts[s][r["player_id"]] for s in SIGNALS}
        r["block"] = {b: sum(r["pct"][s] for s in sig) / len(sig) for b, sig in BLOCKS.items()}
    lv = [r["logv"] for r in recs if r["logv"] is not None]
    med = _median(lv) if lv else 0.0
    for r in recs:
        r["rel_logv"] = None if r["logv"] is None else r["logv"] - med   # 코호트 중앙값 대비(연도별 시세 차 제거)


# ---------------------------------------------------------------- 결과 (S2 이웃용, 검증기도 같은 정의를 쓴다)
OUTCOME_SQL = """
SELECT j.value AS player_id,
       (SELECT v.market_value_eur FROM player_valuation v
         WHERE v.player_id = j.value AND v.date < :as_of ORDER BY v.date DESC LIMIT 1) AS v0,
       (SELECT MAX(v.market_value_eur) FROM player_valuation v
         WHERE v.player_id = j.value AND v.date >= :as_of AND v.date < :end) AS peak
FROM json_each(:ids) j
"""


def cohort_outcomes(conn: sqlite3.Connection, as_of: str, player_ids: list[int], *, visible_before: str) -> dict:
    """코호트 한 개의 3년 결과 {pid: {v0, peak, level_hit, log_growth, growth_hit}}.

    결과 창 [as_of, as_of+3y) 의 끝이 visible_before 보다 늦으면 ValueError(그 결과는 아직 볼 수 없다).
    수준: peak 가 있는 선수 중 top% = (peak 이 자기 이상인 수)/n <= 5% (동점은 불리하게, golden.top_pct 와 같다).
    성장: v0 > 0, peak > 0 인 선수의 ln(peak/v0). growth_hit = 같은 방식 상위 10%.
    """
    end = plus_years(as_of, OUTCOME_YEARS)
    if end > visible_before:
        raise ValueError(f"결과 창 끝 {end} 가 {visible_before} 보다 늦다(누수)")
    rows = conn.execute(OUTCOME_SQL, {"as_of": as_of, "end": end, "ids": json.dumps(sorted(player_ids))}).fetchall()
    out = {r["player_id"]: {"v0": r["v0"], "peak": r["peak"], "level_hit": None, "log_growth": None,
                            "growth_hit": None} for r in rows}
    peaks = {p: o["peak"] for p, o in out.items() if o["peak"] is not None}
    for p, hit in _top_share(peaks, LEVEL_TOP).items():
        out[p]["level_hit"] = hit
    growth = {p: math.log(o["peak"] / o["v0"]) for p, o in out.items() if o["v0"] and o["peak"]}
    for p, g in growth.items():
        out[p]["log_growth"] = g
    for p, hit in _top_share(growth, GROWTH_TOP).items():
        out[p]["growth_hit"] = hit
    return out


def _top_share(values: dict[int, float], share: float) -> dict[int, int]:
    n = len(values)
    srt = sorted(values.values())
    import bisect
    # 자기 이상인 값의 수 = n - (자기보다 작은 값의 수)
    return {p: int((n - bisect.bisect_left(srt, v)) / n <= share) for p, v in values.items()}


# ---------------------------------------------------------------- 수치 도우미
def _median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def avg_ranks(values: list[float]) -> list[float]:
    """1부터 시작하는 평균 순위(동점은 평균)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for t in range(i, j + 1):
            ranks[order[t]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def percentile(values: dict[int, Any]) -> dict[int, float]:
    """코호트 내 백분위 [0,1] (평균 순위). None 은 0.5(중립). 값이 1개 이하이면 0.5."""
    known = {k: v for k, v in values.items() if v is not None}
    out = {k: 0.5 for k in values}
    if len(known) <= 1:
        return out
    keys = sorted(known)
    rk = avg_ranks([known[k] for k in keys])
    n = len(keys)
    for k, r in zip(keys, rk):
        out[k] = (r - 1) / (n - 1)
    return out


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = avg_ranks(xs), avg_ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


# ---------------------------------------------------------------- 설정
@dataclass
class Config:
    """v2 점수 설정. 학습되는 값은 w_level, w_growth(S1 블록 가중치) 뿐이고 k 등은 반복에서 고른다."""
    level_method: str = "s1"          # s1 | s2 | s1+s2 | ...  ('+' 는 코호트 내 백분위 평균)
    growth_method: str = "s1"         # s1 | s2 | s3 | s1+s3 | ...
    w_level: dict[str, float] = field(default_factory=dict)
    w_growth: dict[str, float] = field(default_factory=dict)
    k2: int = 25
    k3: int = 25
    pool_kinds: str = "same"          # same: 같은 종류(여름/겨울) 기준점만 이웃 풀, all: 둘 다
    s3_vector: tuple[str, ...] = S3_VECTOR
    s2_vector: tuple[str, ...] = S2_VECTOR
    blocks: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(BLOCKS))
    w_power: float = 1.0              # S1 가중치 = sign(ρ)·|ρ|^w_power (1 = ρ 그대로, 2 = 강한 신호 강조)
    # S1 가중치 보정 방식. static: w_level/w_growth 를 그대로 쓴다(호출자가 보정).
    # rolling: 평가 기준점 as_of = A 마다, as_of' <= fit_max_as_of 이고 결과 창 끝(as_of'+3y) <= A 인
    #          기준점(여름·겨울 모두)으로만 다시 보정한다(rolling origin). 보정 표본이 없으면 가중치 없음 → 점수 0.
    s1_fit: str = "static"
    fit_max_as_of: str = "2017-07-01"  # train 마지막 기준점(bt2017). 그 이전 bt/w2013~ 포함

    def to_json(self) -> dict:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self.__dict__.items()}


# ---------------------------------------------------------------- 점수
class Context:
    """스냅샷별 신호·결과 캐시(같은 DB 연결에서 여러 번 점수를 낼 때). 결과는 visible_before 별로 따로 둔다."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.features: dict[int, dict[str, list[dict]]] = {}
        self.outcomes: dict[tuple[int, str], dict] = {}
        self._snaps = None

    def feats(self, sid: int) -> dict[str, list[dict]]:
        if sid not in self.features:
            self.features[sid] = cohort_features(self.conn, sid)
        return self.features[sid]

    def snapshots(self) -> list[dict]:
        if self._snaps is None:
            rows = self.conn.execute(
                "SELECT snapshot_id, as_of_date FROM snapshot WHERE built_at IS NOT NULL "
                "AND (substr(as_of_date, 6) IN ('07-01', '01-01')) ORDER BY as_of_date, snapshot_id").fetchall()
            self._snaps = [snapshot_info(self.conn, r["snapshot_id"]) for r in rows]
        return self._snaps

    def outcome(self, sid: int, pos: str, visible_before: str) -> dict:
        key = (sid, pos, visible_before)
        if key not in self.outcomes:
            info = snapshot_info(self.conn, sid)
            ids = [r["player_id"] for r in self.feats(sid)[pos]]
            self.outcomes[key] = cohort_outcomes(self.conn, info["as_of"], ids, visible_before=visible_before)
        return self.outcomes[key]


def _block_values(rec: dict, blocks: dict[str, tuple[str, ...]]) -> dict[str, float]:
    if blocks is BLOCKS or blocks == BLOCKS:
        return rec["block"]
    return {b: sum(rec["pct"][s] for s in sig) / len(sig) for b, sig in blocks.items()}


def s1_scores(recs: list[dict], weights: dict[str, float], blocks=BLOCKS) -> dict[int, float]:
    """S1: 블록 값(코호트 내 백분위 평균)의 가중 합."""
    out = {}
    for r in recs:
        bv = _block_values(r, blocks)
        out[r["player_id"]] = sum(w * bv[b] for b, w in weights.items())
    return out


def _dist2(a: dict, b: dict, vec) -> float:
    return sum((a["pct"][s] - b["pct"][s]) ** 2 for s in vec)


def neighbour_pool(ctx: Context, sid: int, pos: str, *, kinds: str, need_outcome: bool) -> list[dict]:
    """sid 시점에 쓸 수 있는 과거 기준점들(같은 포지션군).

    need_outcome=True(S2): 과거 기준점의 결과 창 끝(as_of'+3y) <= as_of 인 것만, 결과를 붙여 돌려준다.
    need_outcome=False(S3): as_of' < as_of 인 것(as_of' 당시 정보만 쓴다).
    """
    info = snapshot_info(ctx.conn, sid)
    as_of = info["as_of"]
    pool = []
    for sn in ctx.snapshots():
        if kinds == "same" and sn["kind"] != info["kind"]:
            continue
        if need_outcome:
            if plus_years(sn["as_of"], OUTCOME_YEARS) > as_of:
                continue
        elif sn["as_of"] >= as_of:
            continue
        recs = ctx.feats(sn["snapshot_id"])[pos]
        if need_outcome:
            oc = ctx.outcome(sn["snapshot_id"], pos, as_of)
            pool.extend({**r, "outcome": oc[r["player_id"]]} for r in recs)
        else:
            pool.extend(recs)
    return pool


def _nearest(rec: dict, pool: list[dict], vec, k: int) -> list[dict]:
    same_age = [p for p in pool if p["age"] == rec["age"]]
    same_age.sort(key=lambda p: (_dist2(rec, p, vec), p["as_of"], p["player_id"]))
    return same_age[:k]


def s2_scores(recs: list[dict], pool: list[dict], k: int, vec=S2_VECTOR) -> dict[str, dict[int, float | None]]:
    """S2: 같은 나이 과거 기준점 중 궤적 벡터가 가까운 k명의 결과 평균. 이웃이 없으면 None."""
    level, growth = {}, {}
    for r in recs:
        nb = _nearest(r, [p for p in pool if p["outcome"]["level_hit"] is not None], vec, k)
        level[r["player_id"]] = sum(p["outcome"]["level_hit"] for p in nb) / len(nb) if nb else None
        nbg = _nearest(r, [p for p in pool if p["outcome"]["log_growth"] is not None], vec, k)
        growth[r["player_id"]] = sum(p["outcome"]["log_growth"] for p in nbg) / len(nbg) if nbg else None
    return {"level": level, "growth": growth}


def s3_scores(recs: list[dict], pool: list[dict], k: int, vec=S3_VECTOR) -> dict[int, float | None]:
    """S3 저평가: 기대 가치(같은 나이 성과가 가까운 과거 k명의 코호트 중앙값 대비 로그 가치 평균) − 실제. 클수록 저평가."""
    cand = [p for p in pool if p["rel_logv"] is not None]
    out = {}
    for r in recs:
        if r["rel_logv"] is None:
            out[r["player_id"]] = None
            continue
        nb = _nearest(r, cand, vec, k)
        out[r["player_id"]] = (sum(p["rel_logv"] for p in nb) / len(nb) - r["rel_logv"]) if nb else None
    return out


def _combine(parts: list[dict[int, float | None]], ids: list[int]) -> dict[int, float]:
    """여러 점수를 코호트 내 백분위 평균으로 합친다(None 은 중립 0.5)."""
    pcts = [percentile({i: p.get(i) for i in ids}) for p in parts]
    return {i: sum(pc[i] for pc in pcts) / len(pcts) for i in ids}


def score_cohort(ctx: Context, sid: int, pos: str, cfg: Config) -> dict[str, dict[int, float]]:
    """코호트 한 개의 두 점수 {'level': {pid: score}, 'growth': {pid: score}} (클수록 추천)."""
    recs = ctx.feats(sid)[pos]
    ids = [r["player_id"] for r in recs]
    cache: dict[str, dict] = {}

    def part(name: str, target: str) -> dict[int, float | None]:
        if name == "s1":
            if cfg.s1_fit == "rolling":
                wl, wg = rolling_s1_weights(ctx, snapshot_info(ctx.conn, sid)["as_of"], cfg)
                return s1_scores(recs, wl if target == "level" else wg, cfg.blocks)
            return s1_scores(recs, cfg.w_level if target == "level" else cfg.w_growth, cfg.blocks)
        if name == "mv":  # 시장가치 내림차순(as_of 직전 가치). 가치가 없으면 None → 최하위
            return {r["player_id"]: (None if r["v0"] is None else float(r["v0"])) for r in recs}
        if name == "s2":
            if "s2" not in cache:
                cache["s2"] = s2_scores(recs, neighbour_pool(ctx, sid, pos, kinds=cfg.pool_kinds, need_outcome=True),
                                        cfg.k2, cfg.s2_vector)
            return cache["s2"][target]
        if name == "s3":
            if "s3" not in cache:
                cache["s3"] = s3_scores(recs, neighbour_pool(ctx, sid, pos, kinds=cfg.pool_kinds, need_outcome=False),
                                        cfg.k3, cfg.s3_vector)
            return cache["s3"]
        if name in BLOCKS or name in cfg.blocks:
            return {r["player_id"]: _block_values(r, cfg.blocks)[name] for r in recs}
        raise ValueError(f"알 수 없는 점수 {name}")

    out = {}
    for target, method in (("level", cfg.level_method), ("growth", cfg.growth_method)):
        names = method.split("+")
        parts = [part(n, target) for n in names]
        if len(parts) == 1:
            # None(이웃 없음 등)은 최하위로: 점수 정렬에서 맨 뒤
            out[target] = {i: (parts[0][i] if parts[0].get(i) is not None else float("-inf")) for i in ids}
        else:
            out[target] = _combine(parts, ids)
    return out


def s1_fit_bases(ctx: Context, as_of: str, fit_max_as_of: str) -> list[dict]:
    """as_of 시점에 S1 보정에 쓸 수 있는 기준점(스냅샷): as_of' <= fit_max_as_of, as_of'+3y <= as_of."""
    return [sn for sn in ctx.snapshots()
            if sn["as_of"] <= fit_max_as_of and plus_years(sn["as_of"], OUTCOME_YEARS) <= as_of]


def s1_training_rows(ctx: Context, snaps: list[dict], visible_before: str, blocks=BLOCKS):
    """S1 보정 표본. level: (블록 값, level_hit), growth: (블록 값, 코호트 내 로그 성장 백분위).

    결과는 visible_before 기준으로 읽으므로 창 끝이 더 늦은 기준점이 섞이면 cohort_outcomes 가 ValueError.
    """
    lvl, grw = [], []
    for sn in snaps:
        for pos in POS_GROUPS:
            recs = ctx.feats(sn["snapshot_id"])[pos]
            if not recs:
                continue
            oc = ctx.outcome(sn["snapshot_id"], pos, visible_before)
            gp = percentile({p: o["log_growth"] for p, o in oc.items() if o["log_growth"] is not None})
            for r in recs:
                bv = _block_values(r, blocks)
                o = oc[r["player_id"]]
                if o["peak"] is not None:
                    lvl.append((bv, float(o["level_hit"])))
                if o["log_growth"] is not None:
                    grw.append((bv, gp[r["player_id"]]))
    return lvl, grw


def rolling_s1_weights(ctx: Context, as_of: str, cfg: Config) -> tuple[dict, dict]:
    """rolling origin S1 가중치 (level, growth). 결과 창 끝 <= as_of 인 기준점만 쓴다(S2 이웃 규칙과 같다)."""
    key = ("s1w", as_of, cfg.fit_max_as_of, cfg.w_power, tuple(sorted(cfg.blocks.items())))
    cache = ctx.__dict__.setdefault("_s1w", {})
    if key not in cache:
        snaps = s1_fit_bases(ctx, as_of, cfg.fit_max_as_of)
        lvl, grw = s1_training_rows(ctx, snaps, as_of, cfg.blocks)
        cache[key] = (fit_s1_weights(lvl, power=cfg.w_power),
                      fit_s1_weights(grw, allow_negative=("value",), power=cfg.w_power))
    return cache[key]


def fit_s1_weights(rows: list[tuple[dict[str, float], float]], *, allow_negative: tuple[str, ...] = (),
                   power: float = 1.0) -> dict:
    """S1 가중치 = 블록 값과 결과의 Spearman(학습 코호트를 합친 표본). 음수는 0 (allow_negative 블록 제외).

    power != 1 이면 sign(ρ)·|ρ|^power.
    """
    if not rows:
        return {}
    w = {}
    for b in rows[0][0]:
        rho = spearman([r[0][b] for r in rows], [r[1] for r in rows]) or 0.0
        if not (rho > 0 or b in allow_negative):
            rho = 0.0
        w[b] = math.copysign(abs(rho) ** power, rho) if power != 1.0 else rho
    return w


def rank(scores: dict[int, float]) -> list[int]:
    """점수 내림차순, 동점은 player_id 오름차순."""
    return sorted(scores, key=lambda p: (-scores[p], p))


# ---------------------------------------------------------------- GUI '저평가 유망주' 탭 (읽기 전용, 점수 코드는 위 함수 그대로)
# 최종 설정은 bench/v2/configs 의 JSON 을 그대로 읽는다(숫자를 여기서 다시 쓰지 않는다).
# growth = final_mv.json 의 growth_method(S2+S3), k·풀은 Config 기본값(k=25, same). S1 은 final_rolling.json(설명용).
CONFIG_DIR = Path(__file__).resolve().parents[2] / "bench" / "v2" / "configs"
FINAL_CONFIG, EXPLAIN_CONFIG = "final_mv", "final_rolling"
N_NEIGHBOURS_SHOWN = 5


def load_config(name: str = FINAL_CONFIG) -> Config:
    """bench/v2/configs/<name>.json -> Config (없는 키는 Config 기본값)."""
    data = json.loads((CONFIG_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return Config(**{k: (tuple(v) if k.endswith("_vector") else v) for k, v in data.items()})


def max_valuation_date(conn: sqlite3.Connection) -> str | None:
    return conn.execute("SELECT MAX(date) FROM player_valuation").fetchone()[0]


def hindsight_available(as_of: str, max_valuation: str | None) -> bool:
    """기준점 뒤 3년 결과 창이 데이터 안에서 끝났는가(창 끝 as_of+3y <= 최대 시장가치 날짜, 검증기와 같은 규칙)."""
    return max_valuation is not None and plus_years(as_of, OUTCOME_YEARS) <= max_valuation


def v2_base_points(conn: sqlite3.Connection) -> list[dict]:
    """코호트를 만들 수 있는 v2 기준점(빌드된 7/1·1/1 스냅샷), 최신순.

    여름은 그 시즌 완료 집계가, 겨울은 player_season_partial 이 있어야 한다.
    각 항목: snapshot_info 키 + hindsight(사후 결과 창이 끝났는지).
    """
    mv = max_valuation_date(conn)
    out = []
    for info in Context(conn).snapshots():
        row = conn.execute(
            "SELECT 1 FROM v_player_season_asof_all WHERE snapshot_id = ? AND season = ? AND is_partial = ? "
            "AND league_minutes >= ? AND age <= ? LIMIT 1",
            (info["snapshot_id"], info["season"], info["partial"], info["min_minutes"], MAX_AGE)).fetchone()
        if row is not None:
            out.append({**info, "hindsight": hindsight_available(info["as_of"], mv)})
    return sorted(out, key=lambda i: (i["as_of"], i["snapshot_id"]), reverse=True)


_ROW_INFO_SQL = """
SELECT j.value AS player_id, p.name, s.league_minutes, s.main_club_id, c.name AS club_name
FROM json_each(:ids) j
JOIN player p ON p.player_id = j.value
LEFT JOIN v_player_season_asof_all s
       ON s.player_id = j.value AND s.snapshot_id = :snap AND s.season = :s AND s.is_partial = :partial
LEFT JOIN club c ON c.club_id = s.main_club_id
"""


def undervalued_prospects(conn: sqlite3.Connection, snapshot_id: int, pos_group: str, *, top_n: int = 20,
                          ctx: Context | None = None, with_s1_score: bool = False) -> list[dict]:
    """기준점·포지션군 코호트의 최종 growth 점수(S2+S3) 상위 top_n 과 설명 자료.

    각 행: rank, player_id, name, age(시즌 시작 나이, 코호트 기준), age_asof(as_of 만 나이), club_name, league_minutes, value_eur(as_of 직전 가치),
    score(최종 growth), s2_log_growth, s2_multiple(=exp, 비슷한 과거 선수 3년 성장 기하평균 배수),
    s3_gap(log10, 기대 - 실제), expected_value_eur, blocks(S1 블록 백분위 0~1, 가중치와 무관),
    s1_growth(with_s1_score=True 일 때만: rolling S1 growth 점수의 코호트 내 백분위, 설명용),
    neighbours(S2 성장 이웃 가까운 순 5명: 결과 창 끝 <= as_of), cohort_n,
    hindsight(사후 결과 {peak_eur, multiple} 또는 None: 창이 끝나지 않았으면 None. 점수 계산 뒤에 따로 읽는다).
    """
    if pos_group not in POS_GROUPS:
        raise ValueError(f"포지션군은 {POS_GROUPS} 중 하나: {pos_group}")
    ctx = ctx or Context(conn)
    info = snapshot_info(conn, snapshot_id)
    as_of = info["as_of"]
    cfg = load_config(FINAL_CONFIG)
    recs = ctx.feats(snapshot_id)[pos_group]
    if not recs:
        return []
    scores = score_cohort(ctx, snapshot_id, pos_group, cfg)["growth"]
    order = rank(scores)[:top_n]
    by_id = {r["player_id"]: r for r in recs}
    top = [by_id[p] for p in order]

    # 설명: 같은 S2/S3 정의를 상위 행에 대해서만 다시 계산한다(각 행은 독립이라 값이 같다).
    # S2 growth 이웃 = s2_scores 의 growth 쪽과 같은 _nearest 호출(같은 풀·벡터·k).
    pool2 = [p for p in neighbour_pool(ctx, snapshot_id, pos_group, kinds=cfg.pool_kinds, need_outcome=True)
             if p["outcome"]["log_growth"] is not None]
    nbs, s2 = {}, {}
    for r in top:
        nb = _nearest(r, pool2, cfg.s2_vector, cfg.k2)
        nbs[r["player_id"]] = nb[:N_NEIGHBOURS_SHOWN]
        s2[r["player_id"]] = sum(p["outcome"]["log_growth"] for p in nb) / len(nb) if nb else None
    s3 = s3_scores(top, neighbour_pool(ctx, snapshot_id, pos_group, kinds=cfg.pool_kinds, need_outcome=False),
                   cfg.k3, cfg.s3_vector)
    s1: dict[int, float] = {}
    if with_s1_score:      # rolling S1(설명용) growth 점수의 코호트 내 백분위. 보정 표본을 읽느라 수 초 걸린다.
        explain = load_config(EXPLAIN_CONFIG)
        if explain.s1_fit == "rolling":
            _wl, wg = rolling_s1_weights(ctx, as_of, explain)
        else:
            wg = explain.w_growth
        s1 = percentile(s1_scores(recs, wg, explain.blocks)) if wg else {}

    ids = sorted(set(order) | {n["player_id"] for nb in nbs.values() for n in nb})
    names = {r["player_id"]: r["name"] for r in conn.execute(
        "SELECT j.value AS player_id, p.name FROM json_each(?) j JOIN player p ON p.player_id = j.value",
        (json.dumps(ids),))}
    row_info = {r["player_id"]: dict(r) for r in conn.execute(_ROW_INFO_SQL, {
        "ids": json.dumps(order), "snap": snapshot_id, "s": info["season"], "partial": info["partial"]})}

    rows = []
    for i, r in enumerate(top, start=1):
        pid = r["player_id"]
        ri = row_info.get(pid, {})
        g, gap = s2.get(pid), s3.get(pid)
        rows.append({
            "rank": i, "player_id": pid, "name": names.get(pid, f"#{pid}"), "age": r["age"],
            "age_asof": math.floor(-r["youth"]), "club_name": ri.get("club_name"), "league_minutes": ri.get("league_minutes"),
            "value_eur": r["v0"], "score": scores[pid],
            "s2_log_growth": g, "s2_multiple": None if g is None else math.exp(g),
            "s3_gap": gap,
            "expected_value_eur": None if gap is None or not r["v0"] else r["v0"] * 10 ** gap,
            "s1_growth": s1.get(pid), "blocks": dict(r["block"]), "cohort_n": len(recs),
            "neighbours": [{
                "player_id": n["player_id"], "name": names.get(n["player_id"], f"#{n['player_id']}"),
                "snapshot_id": n["snapshot_id"], "as_of": n["as_of"], "kind": n["kind"], "season": n["season"],
                "age": n["age"], "value_eur": n["outcome"]["v0"], "peak_eur": n["outcome"]["peak"],
                "multiple": math.exp(n["outcome"]["log_growth"]),
                "window_end": plus_years(n["as_of"], OUTCOME_YEARS),
            } for n in nbs[pid]],
            "hindsight": None,
        })
    # 사후 결과: 점수·순위가 정해진 뒤에만 읽는다(점수에 쓰지 않는다). 창이 끝나지 않았으면 None.
    mv = max_valuation_date(conn)
    if hindsight_available(as_of, mv):
        oc = cohort_outcomes(conn, as_of, order, visible_before=mv)
        for row in rows:
            o = oc.get(row["player_id"], {})
            peak, v0 = o.get("peak"), o.get("v0")
            row["hindsight"] = {"peak_eur": peak, "multiple": (peak / v0) if peak and v0 else None}
    return rows


def shared_context(conn: sqlite3.Connection, store: dict) -> Context:
    """연결마다 새로 만들되 신호·결과 캐시는 store 에 두고 이어 쓰는 Context.

    GUI 처럼 작업마다 새 연결을 여는 호출자가 같은 DB 를 거듭 읽을 때 쓴다(DB 가 바뀌지 않는다는 전제).
    캐시 키는 Context 와 같다(스냅샷, (스냅샷, 포지션, visible_before)).
    """
    ctx = Context(conn)
    ctx.features = store.setdefault("features", {})
    ctx.outcomes = store.setdefault("outcomes", {})
    return ctx
