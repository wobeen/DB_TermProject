"""v2 검증기: 고정 규칙(학습 없음). 반복 중에는 이 파일을 바꾸지 않는다.

코호트: 스냅샷 하나 x 포지션군. 여름 bt{Y} = 시즌 Y-1, 리그 900분 이상. 겨울 w{Y} = 진행 중 시즌 Y-1 부분 집계,
리그 450분 이상. 둘 다 시즌 시작 나이 21세 이하(scouting.services.prospects.cohort_features 와 같은 정의).
결과: prospects.cohort_outcomes (3년 창 [as_of, as_of+3y), 창 끝 <= 최대 시장가치 날짜인 기준점만).
- level: peak 가 있는 선수 중 상위 5% (positives). 지표 P@10, AP.
- growth: v0, peak 가 있는 선수의 ln(peak/v0). 지표 Spearman ρ(점수, 로그 성장), P@10(상위 10% 성장).
코호트 포함 조건: level 은 평가 집합 10명 이상이고 positive 1명 이상, growth 는 평가 집합 10명 이상.
순위 동점은 player_id 오름차순. 점수 None/-inf 는 맨 뒤.
분할별·종류(summer/winter/all)별로 코호트 평균을 낸다.
"""

from __future__ import annotations

import math
import sqlite3

SPLITS = {
    "train": {"summer": ("bt2015", "bt2016", "bt2017"), "winter": ("w2015", "w2016", "w2017")},
    "val": {"summer": ("bt2018", "bt2019"), "winter": ("w2018", "w2019")},
    "test": {"summer": ("bt2020", "bt2021", "bt2022", "bt2023"), "winter": ("w2020", "w2021", "w2022", "w2023")},
}
POS_GROUPS = ("GK", "DF", "MF", "FW")
K_EVAL = 10
MIN_EVAL_N = 10


def max_valuation_date(conn: sqlite3.Connection) -> str:
    return conn.execute("SELECT MAX(date) FROM player_valuation").fetchone()[0]


def cohorts(conn: sqlite3.Connection, split: str) -> list[dict]:
    """분할의 평가 코호트 [{name, snapshot_id, as_of, kind, pos}] — 3년 창이 완료된 스냅샷만."""
    from scouting.services.prospects import plus_years
    cutoff = max_valuation_date(conn)
    out = []
    for kind, names in SPLITS[split].items():
        for name in names:
            row = conn.execute("SELECT snapshot_id, as_of_date FROM snapshot WHERE name = ?", (name,)).fetchone()
            if row is None:
                raise ValueError(f"스냅샷 {name} 이 없다 (bench/v2/build_snapshots.py)")
            if plus_years(row[1], 3) > cutoff:
                continue  # 결과 창 미완료 → 제외
            for pos in POS_GROUPS:
                out.append({"name": name, "snapshot_id": row[0], "as_of": row[1], "kind": kind, "pos": pos})
    return out


def ranking(scores: dict[int, float | None], ids) -> list[int]:
    def key(p):
        s = scores.get(p)
        s = -math.inf if s is None else s
        return (-s, p)
    return sorted(ids, key=key)


def precision_at_k(ranked: list[int], positives: set[int], k: int = K_EVAL) -> float:
    return sum(1 for p in ranked[:k] if p in positives) / k


def average_precision(ranked: list[int], positives: set[int]) -> float | None:
    if not positives:
        return None
    hits, total = 0, 0.0
    for i, p in enumerate(ranked, 1):
        if p in positives:
            hits += 1
            total += hits / i
    return total / len(positives)


def _avg_ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for t in range(i, j + 1):
            r[order[t]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = _avg_ranks(xs), _avg_ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return 0.0  # 상수 점수 = 순위 정보 없음
    return sxy / math.sqrt(sxx * syy)


def cohort_metrics(outcomes: dict[int, dict], level_scores: dict, growth_scores: dict) -> dict:
    """코호트 한 개의 지표. 포함 조건을 못 채운 목표는 None."""
    L = sorted(p for p, o in outcomes.items() if o["peak"] is not None)
    pos_l = {p for p in L if outcomes[p]["level_hit"]}
    G = sorted(p for p, o in outcomes.items() if o["log_growth"] is not None)
    pos_g = {p for p in G if outcomes[p]["growth_hit"]}
    m = {"n_level": len(L), "n_level_pos": len(pos_l), "n_growth": len(G),
         "level_ap": None, "level_p10": None, "growth_rho": None, "growth_p10": None}
    if len(L) >= MIN_EVAL_N and pos_l:
        r = ranking(level_scores, L)
        m["level_ap"], m["level_p10"] = average_precision(r, pos_l), precision_at_k(r, pos_l)
    if len(G) >= MIN_EVAL_N:
        r = ranking(growth_scores, G)
        sc = [-math.inf if growth_scores.get(p) is None else growth_scores[p] for p in G]
        m["growth_rho"] = spearman(sc, [outcomes[p]["log_growth"] for p in G])
        m["growth_p10"] = precision_at_k(r, pos_g)
    return m


METRICS = ("level_ap", "level_p10", "growth_rho", "growth_p10")


def aggregate(rows: list[dict]) -> dict:
    """rows: [{kind, level_ap, ...}] → {kind|'all': {metric: 평균, metric_n: 코호트 수}}."""
    out = {}
    for kind in ("summer", "winter", "all"):
        rs = [r for r in rows if kind == "all" or r["kind"] == kind]
        agg = {}
        for m in METRICS:
            vals = [r[m] for r in rs if r.get(m) is not None]
            agg[m] = sum(vals) / len(vals) if vals else None
            agg[m + "_n"] = len(vals)
        out[kind] = agg
    return out
