"""골든 세트 검증: 유명 선수들이 '그 당시' 추천기에서 몇 위였는지 잰다.

여름 기준점: 각 선수의 기준 시즌 s(21세 이하에 처음 리그 900분 이상 뛴 시즌)가 끝난 시점, 즉 스냅샷
as_of = (s+1)-07-01 에서 같은 포지션군 코호트(시즌 s, 시즌 시작 나이 21세 이하, 리그 900분 이상) 안의 순위를 구한다.

겨울 기준점: as_of = (s+1)-01-01 까지 진행 중 시즌 s 에서 리그 450분 이상(시즌 시작 나이 21세 이하)을
처음 채운 시점. 겨울 스냅샷 w{s+1} 의 player_season_partial(as_of 미만 경기만 집계)로 판정하고, 코호트도 같은 조건
(부분 시즌 s, 같은 포지션군, 450분 이상, 21세 이하)으로 만든다. 여름 기준점보다 이르지 않으면 여름을 쓴다.
부분 시즌에는 z-score가 없으므로 유사도는 겨울 기준점에서 계산하지 않는다('-').

코호트에서 '이미 월클' 라벨을 받은 선수도 빼지 않는다(현재 추천기는 빼므로, 제외 여부는 따로 표시한다).
결과는 고정 규칙으로만 계산한다(학습 없음). 이 명단은 결과를 알고 고른 것이므로 가중치 보정에 쓰지 않는다.

사용: python bench/golden.py [--db PATH]
산출: bench/results/golden.csv, bench/results/golden_summary.md
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import derive  # noqa: E402
from scouting.db import connect, db_path  # noqa: E402
from scouting.services.knn import knn  # noqa: E402
from scouting.services.recommend import _sim_score  # noqa: E402

GOLDEN = ROOT / "bench" / "golden_players.csv"
OUT = ROOT / "bench" / "results"
K, POOL_LAG, MIN_MINUTES, MAX_AGE = 25, 3, 900, 21
WINTER_MIN_MINUTES = 450  # 겨울(반 시즌) 기준: 여름 900분의 절반
DEFS = {1: "peak_value_50m", 2: "big5_cl_regular"}
LEVEL_TOP = 0.05  # 수준 정답: 3년 내 최고 가치가 코호트(같은 시즌·포지션) 상위 5%

# 시즌 시작 나이 기준 코호트(골든 기준 시즌 정의와 같다). 월클 제외 없음.
COHORT_SQL = """
SELECT ps.player_id AS player_id, ps.age AS age
FROM v_player_season_asof ps
WHERE ps.snapshot_id = :snap AND ps.season = :L AND ps.pos_group = :pos
  AND ps.league_minutes >= :min_minutes AND ps.age <= :max_age
"""
WINTER_COHORT_SQL = """
SELECT pp.player_id FROM player_season_partial pp
WHERE pp.snapshot_id = :snap AND pp.season = :L AND pp.pos_group = :pos
  AND pp.league_minutes >= :min_minutes AND pp.age <= :max_age
"""

BUILD_LOG: list[dict] = []  # 이번 실행에서 새로 빌드한 스냅샷(이름, 초, DB 크기 증가)


def _ensure(conn, name: str, as_of: str) -> int:
    sid = derive.create_snapshot(conn, name, as_of)
    built = conn.execute("SELECT built_at FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]
    if built is None:
        print(f"  스냅샷 {name} (as_of {as_of}) 빌드 중 ...", flush=True)
        size0, t0 = _db_bytes(conn), time.perf_counter()
        rep = derive.build_snapshot(conn, sid)
        BUILD_LOG.append({"name": name, "seconds": round(time.perf_counter() - t0, 1),
                          "db_growth_mb": round((_db_bytes(conn) - size0) / 1e6, 1), "partial_rows": rep["partial"]})
        print(f"    {BUILD_LOG[-1]}", flush=True)
    return sid


def _db_bytes(conn) -> int:
    return conn.execute("SELECT page_count * page_size FROM pragma_page_count(), pragma_page_size()").fetchone()[0]


def ensure_snapshot(conn, season: int) -> int:
    """기준 시즌 s 를 마지막 시즌으로 보는 여름 스냅샷 bt{s+1} 을 만든다(없거나 미빌드면 빌드)."""
    return _ensure(conn, f"bt{season + 1}", f"{season + 1}-07-01")


def ensure_winter_snapshot(conn, season: int) -> int:
    """시즌 s 중간(as_of (s+1)-01-01)의 겨울 스냅샷 w{s+1}. 부분 시즌 s 가 player_season_partial 에 들어간다."""
    return _ensure(conn, f"w{season + 1}", f"{season + 1}-01-01")


def latest_value(conn, pid: int, before: str):
    row = conn.execute(
        "SELECT market_value_eur FROM player_valuation WHERE player_id = ? AND date < ? ORDER BY date DESC LIMIT 1",
        (pid, before)).fetchone()
    return row[0] if row else None


def peak_value(conn, pid: int, lo: str, hi: str):
    return conn.execute(
        "SELECT MAX(market_value_eur) FROM player_valuation WHERE player_id = ? AND date >= ? AND date < ?",
        (pid, lo, hi)).fetchone()[0]


def top_pct(scores: dict[int, float], pid: int) -> float | None:
    """pid 의 순위를 상위 %로 (1위 = 1/n). 점수가 없으면 None. 동점은 불리하게(같은 점수 전부 앞에 둠)."""
    if pid not in scores:
        return None
    s = scores[pid]
    better_or_equal = sum(1 for v in scores.values() if v >= s)
    return 100.0 * better_or_equal / len(scores)


def _plus_years(as_of: str, years: int) -> str:
    return f"{int(as_of[:4]) + years}{as_of[4:]}"


def _cohort_data(conn, sid: int, as_of: str, cohort: list[int], sims: dict) -> dict:
    end = _plus_years(as_of, 3)
    v0 = {c: latest_value(conn, c, as_of) for c in cohort}
    v3 = {c: peak_value(conn, c, as_of, end) for c in cohort}
    wc = {d: {r[0] for r in conn.execute(
        "SELECT player_id FROM world_class_label WHERE snapshot_id = ? AND def_id = ? AND is_world_class = 1",
        (sid, d))} for d in DEFS}
    return {"cohort": cohort, "v0": v0, "v3": v3, "sims": sims, "wc": wc, "as_of": as_of, "end": end}


def _measure(c: dict, pid: int, cutoff: str) -> dict:
    mv = {k: float(v) for k, v in c["v0"].items() if v is not None}
    growth = {k: c["v3"][k] / c["v0"][k] for k in c["cohort"] if c["v0"].get(k) and c["v3"].get(k)}
    level = {k: float(v) for k, v in c["v3"].items() if v is not None}
    complete = c["end"] <= cutoff
    lvl = round(top_pct(level, pid), 1) if complete and pid in level else None
    sim = lambda d: round(top_pct(c["sims"][d], pid), 1) if d in c["sims"] and pid in c["sims"][d] else None  # noqa: E731
    return {
        "as_of": c["as_of"], "in_cohort": 1, "cohort_n": len(c["cohort"]),
        "value_at_base_m": c["v0"][pid] / 1e6 if c["v0"].get(pid) else None,
        "peak_3y_m": c["v3"][pid] / 1e6 if complete and c["v3"].get(pid) else None,
        "growth_3y": round(growth[pid], 2) if complete and pid in growth else None,
        "level_top_pct": lvl,
        "level_hit": None if lvl is None else int(lvl <= LEVEL_TOP * 100),
        "growth_top_pct": round(top_pct(growth, pid), 1) if complete and pid in growth else None,
        "mv_top_pct": round(top_pct(mv, pid), 1) if pid in mv else None,
        "sim1_top_pct": sim(1), "sim2_top_pct": sim(2),
        "excluded_def1": int(pid in c["wc"][1]), "excluded_def2": int(pid in c["wc"][2]),
    }


def _summer_cohort(conn, cache, s: int, pos: str) -> dict:
    sid = ensure_snapshot(conn, s)
    key = ("summer", s, pos)
    if key not in cache:
        params = {"snap": sid, "L": s, "pos": pos, "min_minutes": MIN_MINUTES, "max_age": MAX_AGE}
        cohort = [r[0] for r in conn.execute(COHORT_SQL, params)]
        sims = {}
        for d in DEFS:
            nb = knn(conn, COHORT_SQL, snapshot_id=sid, base_season=s, pos_group=pos, k=K,
                     pool_max_season=s - POOL_LAG, def_id=d,
                     params={"min_minutes": MIN_MINUTES, "max_age": MAX_AGE})
            sims[d] = {c: _sim_score(n) for c, n in nb.items()}
        cache[key] = _cohort_data(conn, sid, f"{s + 1}-07-01", cohort, sims)
    return cache[key]


def _winter_cohort(conn, cache, s: int, pos: str) -> dict:
    sid = ensure_winter_snapshot(conn, s)
    key = ("winter", s, pos)
    if key not in cache:
        params = {"snap": sid, "L": s, "pos": pos, "min_minutes": WINTER_MIN_MINUTES, "max_age": MAX_AGE}
        cohort = [r[0] for r in conn.execute(WINTER_COHORT_SQL, params)]
        cache[key] = _cohort_data(conn, sid, f"{s + 1}-01-01", cohort, {})
    return cache[key]


def winter_candidates(conn, pid: int, summer_season: int) -> list[int]:
    """겨울 기준점 후보 시즌(오름차순). 전체 시즌 450분·21세 이하는 '그 시즌 1월까지 450분'의 필요조건이라
    빌드할 겨울 스냅샷 수를 줄이는 데만 쓴다. 실제 판정은 부분 집계로 한다."""
    return [r[0] for r in conn.execute(
        "SELECT season FROM player_season WHERE player_id = ? AND season <= ? AND age <= ? AND league_minutes >= ? "
        "ORDER BY season", (pid, summer_season, MAX_AGE, WINTER_MIN_MINUTES))]


def evaluate(conn) -> list[dict]:
    derive.ensure_partial_schema(conn)
    rows = list(csv.DictReader(GOLDEN.open(encoding="utf-8")))
    cutoff = conn.execute("SELECT MAX(date) FROM player_valuation").fetchone()[0]
    cache: dict[tuple, dict] = {}
    out = []
    for g in rows:
        pid, s = int(g["player_id"]), int(g["base_season"])
        pos = conn.execute("SELECT pos_group FROM player WHERE player_id = ?", (pid,)).fetchone()[0]
        c = _summer_cohort(conn, cache, s, pos)
        summer = ({**g, "base": "summer", "pos_group": pos, **_measure(c, pid, cutoff)} if pid in c["cohort"]
                  else {**g, "base": "summer", "pos_group": pos, "as_of": c["as_of"], "in_cohort": 0})
        out.append(summer)
        for ws in winter_candidates(conn, pid, s):   # (ws+1)-01-01 < (s+1)-07-01 이므로 모두 여름보다 이르다
            wc = _winter_cohort(conn, cache, ws, pos)
            if pid in wc["cohort"]:
                out.append({**g, "base": "winter", "base_season": ws, "pos_group": pos, **_measure(wc, pid, cutoff)})
                break
    return out


def _months_between(a: str, b: str) -> int:
    da, db = date.fromisoformat(a), date.fromisoformat(b)
    return (db.year - da.year) * 12 + (db.month - da.month)


def _chosen(rows: list[dict]) -> list[dict]:
    """선수별 사용 기준점: 겨울 기준점이 있으면(항상 여름보다 이르다) 겨울, 아니면 여름."""
    by: dict[str, dict] = {}
    for r in rows:
        if r["player_id"] not in by or r["base"] == "winter":
            by[r["player_id"]] = r
    return list(by.values())


def summarize(rows: list[dict]) -> str:
    summer = [r for r in rows if r["base"] == "summer"]
    chosen = _chosen(rows)

    def stat(rs, role, col):
        vals = [r[col] for r in rs if r.get("role") == role and r.get(col) is not None]
        if not vals:
            return "-", "-"
        return f"{statistics.median(vals):.1f}", f"{sum(v <= 10 for v in vals)}/{len(vals)}"

    def hits(rs, role):
        vals = [r["level_hit"] for r in rs if r.get("role") == role and r.get("level_hit") is not None]
        return f"{sum(vals)}/{len(vals)}"

    cols = [("mv_top_pct", "시장가치 순위"), ("sim1_top_pct", "유사도 (정의1: 시장가치 €50M)"),
            ("sim2_top_pct", "유사도 (정의2: 빅5 주전+CL)")]
    lines = ["# 골든 세트 검증 결과", "",
             "값은 '그 당시 같은 시즌·포지션 코호트에서 상위 몇 %였는가'(작을수록 좋음). "
             "양성은 작아야 하고, 대조군은 양성보다 커야(덜 추천돼야) 좋다.", "",
             f"수준 정답(level_hit): 기준점부터 3년 내 최고 시장가치가 코호트 상위 {LEVEL_TOP * 100:.0f}% 안. "
             f"여름 기준점 양성 {hits(summer, 'positive')}, 대조군 {hits(summer, 'control')}. "
             f"선수별 기준점(겨울 우선) 양성 {hits(chosen, 'positive')}, 대조군 {hits(chosen, 'control')}.", "",
             "## 여름 기준점 (as_of = 기준 시즌 다음 해 7/1, 리그 900분)", "",
             "| 방식 | 양성 중앙값 | 양성 상위 10% 안 | 대조군 중앙값 | 대조군 상위 10% 안 |", "|---|---|---|---|---|"]
    for col, label in cols:
        pm, pt = stat(summer, "positive", col)
        cm, ct = stat(summer, "control", col)
        lines.append(f"| {label} | {pm} | {pt} | {cm} | {ct} |")
    pm, pt = stat(chosen, "positive", "mv_top_pct")
    cm, ct = stat(chosen, "control", "mv_top_pct")
    lines += ["", "## 선수별 기준점 (겨울 기준점이 있으면 겨울: as_of = 1/1, 그 시즌 리그 450분)", "",
              "| 방식 | 양성 중앙값 | 양성 상위 10% 안 | 대조군 중앙값 | 대조군 상위 10% 안 |", "|---|---|---|---|---|",
              f"| 시장가치 순위 | {pm} | {pt} | {cm} | {ct} |",
              "", "겨울 기준점에는 부분 시즌 z-score가 없어 유사도를 계산하지 않는다."]
    ex1 = sum(r.get("excluded_def1", 0) for r in summer if r.get("role") == "positive")
    ex2 = sum(r.get("excluded_def2", 0) for r in summer if r.get("role") == "positive")
    npos = sum(1 for r in summer if r.get("role") == "positive" and r.get("in_cohort"))
    lines += ["", f"현재 추천기는 '이미 월클' 라벨 선수를 후보에서 뺀다. 양성 {npos}명 중 여름 기준점에 이미 제외되는 선수: "
                  f"정의1 {ex1}명, 정의2 {ex2}명.", "",
              "## 선수별 (선수당 한 행, 사용 기준점)", "",
              "| 선수 | 구분 | 포지션 | 기준 | 기준 시즌 | as_of | 당시 가치(€M) | 3년 내 최고(€M) | 배수 | 수준 상위% | 수준 적중 "
              "| 성장 상위% | 시장가치 상위% | 유사도1 상위% | 유사도2 상위% | 정의1 제외 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    fmt = lambda v, f="{:.1f}": "-" if v is None else f.format(v)  # noqa: E731
    for r in chosen:
        if not r.get("in_cohort"):
            lines.append(f"| {r['name']} | {r['role']} | {r['pos_group']} | {r['base']} | {r['base_season']} | "
                         f"{r['as_of']} | 코호트 밖 ||||||||||")
            continue
        hit = "-" if r["level_hit"] is None else ("O" if r["level_hit"] else "")
        lines.append(
            f"| {r['name']} | {r['role']} | {r['pos_group']} | {r['base']} | {r['base_season']} | {r['as_of']} | "
            f"{fmt(r['value_at_base_m'])} | {fmt(r['peak_3y_m'])} | {fmt(r['growth_3y'])} | {fmt(r['level_top_pct'])} | "
            f"{hit} | {fmt(r['growth_top_pct'])} | {fmt(r['mv_top_pct'])} | {fmt(r['sim1_top_pct'])} | "
            f"{fmt(r['sim2_top_pct'])} | {'예' if r['excluded_def1'] else ''} |")
    lines += ["", "## 겨울 기준점 vs 여름 기준점 (양성)", "",
              "| 선수 | 겨울 as_of | 여름 as_of | 몇 달 먼저 | 겨울 가치(€M) | 여름 가치(€M) | 겨울 시장가치 상위% "
              "| 여름 시장가치 상위% | 겨울 수준 상위% | 여름 수준 상위% |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    summer_by = {r["player_id"]: r for r in summer}
    no_winter = []
    for r in chosen:
        if r.get("role") != "positive":
            continue
        sr = summer_by[r["player_id"]]
        if r["base"] != "winter":
            no_winter.append(r["name"])
            continue
        lines.append(
            f"| {r['name']} | {r['as_of']} | {sr['as_of']} | {_months_between(r['as_of'], sr['as_of'])} | "
            f"{fmt(r['value_at_base_m'])} | {fmt(sr.get('value_at_base_m'))} | {fmt(r['mv_top_pct'])} | "
            f"{fmt(sr.get('mv_top_pct'))} | {fmt(r['level_top_pct'])} | {fmt(sr.get('level_top_pct'))} |")
    lines += ["", "겨울 기준점이 없는 양성(그 시즌 1월까지 21세 이하로 리그 450분을 못 채움, 또는 수록 리그 밖): "
              + (", ".join(no_winter) if no_winter else "없음") + "."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="골든 세트(유명 선수) 검증")
    ap.add_argument("--db", help="DB 경로 (기본 data/scouting.sqlite)")
    args = ap.parse_args(argv)
    conn = connect(args.db)
    try:
        rows = evaluate(conn)
    finally:
        conn.close()
    OUT.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / "golden.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    text = summarize(rows)
    (OUT / "golden_summary.md").write_text(text, encoding="utf-8")
    print(text)
    for b in BUILD_LOG:
        print(f"새 스냅샷 {b['name']}: {b['seconds']}s, DB +{b['db_growth_mb']}MB, 부분 {b['partial_rows']}행")
    print(f"DB: {db_path(args.db)} ({db_path(args.db).stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
