"""골든 세트 검증: 유명 선수들이 '그 당시' 추천기에서 몇 위였는지 잰다.

각 선수의 기준 시즌 s(21세 이하에 처음 리그 900분 이상 뛴 시즌)가 끝난 시점, 즉 스냅샷 as_of = (s+1)-07-01 에서
같은 포지션군 코호트(시즌 s, 시즌 시작 나이 21세 이하, 리그 900분 이상) 안의 순위를 방식별로 구한다.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import derive  # noqa: E402
from scouting.db import connect  # noqa: E402
from scouting.services.knn import knn  # noqa: E402
from scouting.services.recommend import _sim_score  # noqa: E402

GOLDEN = ROOT / "bench" / "golden_players.csv"
OUT = ROOT / "bench" / "results"
K, POOL_LAG, MIN_MINUTES, MAX_AGE = 25, 3, 900, 21
DEFS = {1: "peak_value_50m", 2: "big5_cl_regular"}
LEVEL_TOP = 0.01  # 수준 정답: 3년 내 최고 가치가 코호트(같은 시즌·포지션) 상위 1%

# 시즌 시작 나이 기준 코호트(골든 기준 시즌 정의와 같다). 월클 제외 없음.
COHORT_SQL = """
SELECT ps.player_id AS player_id, ps.age AS age
FROM v_player_season_asof ps
WHERE ps.snapshot_id = :snap AND ps.season = :L AND ps.pos_group = :pos
  AND ps.league_minutes >= :min_minutes AND ps.age <= :max_age
"""


def ensure_snapshot(conn, season: int) -> int:
    """기준 시즌 s 를 마지막 시즌으로 보는 스냅샷 bt{s+1} 을 만든다(없거나 미빌드면 빌드)."""
    name, as_of = f"bt{season + 1}", f"{season + 1}-07-01"
    sid = derive.create_snapshot(conn, name, as_of)
    built = conn.execute("SELECT built_at FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]
    if built is None:
        print(f"  스냅샷 {name} 빌드 중 ...", flush=True)
        derive.build_snapshot(conn, sid)
    return sid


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


def evaluate(conn) -> list[dict]:
    rows = list(csv.DictReader(GOLDEN.open(encoding="utf-8")))
    cutoff = conn.execute("SELECT MAX(date) FROM player_valuation").fetchone()[0]
    cache: dict[tuple, dict] = {}
    out = []
    for g in rows:
        pid, s = int(g["player_id"]), int(g["base_season"])
        pos = conn.execute("SELECT pos_group FROM player WHERE player_id = ?", (pid,)).fetchone()[0]
        sid = ensure_snapshot(conn, s)
        as_of, end = f"{s + 1}-07-01", f"{s + 4}-07-01"
        key = (sid, pos)
        if key not in cache:
            params = {"snap": sid, "L": s, "pos": pos, "min_minutes": MIN_MINUTES, "max_age": MAX_AGE}
            cohort = [r[0] for r in conn.execute(COHORT_SQL, params)]
            v0 = {c: latest_value(conn, c, as_of) for c in cohort}
            v3 = {c: peak_value(conn, c, as_of, end) for c in cohort}
            sims = {}
            for d in DEFS:
                nb = knn(conn, COHORT_SQL, snapshot_id=sid, base_season=s, pos_group=pos, k=K,
                         pool_max_season=s - POOL_LAG, def_id=d,
                         params={"min_minutes": MIN_MINUTES, "max_age": MAX_AGE})
                sims[d] = {c: _sim_score(n) for c, n in nb.items()}
            wc = {d: {r[0] for r in conn.execute(
                "SELECT player_id FROM world_class_label WHERE snapshot_id = ? AND def_id = ? AND is_world_class = 1",
                (sid, d))} for d in DEFS}
            cache[key] = {"cohort": cohort, "v0": v0, "v3": v3, "sims": sims, "wc": wc}
        c = cache[key]
        if pid not in c["cohort"]:
            out.append({**g, "pos_group": pos, "in_cohort": 0})
            continue
        mv = {k: float(v) for k, v in c["v0"].items() if v is not None}
        growth = {k: c["v3"][k] / c["v0"][k] for k in c["cohort"] if c["v0"].get(k) and c["v3"].get(k)}
        level = {k: float(v) for k, v in c["v3"].items() if v is not None}
        complete = end <= cutoff
        out.append({
            **g, "pos_group": pos, "in_cohort": 1, "cohort_n": len(c["cohort"]),
            "value_at_base_m": (c["v0"][pid] or 0) / 1e6 if c["v0"].get(pid) else None,
            "peak_3y_m": c["v3"][pid] / 1e6 if complete and c["v3"].get(pid) else None,
            "growth_3y": round(growth[pid], 2) if complete and pid in growth else None,
            "level_top_pct": round(top_pct(level, pid), 1) if complete and pid in level else None,
            "growth_top_pct": round(top_pct(growth, pid), 1) if complete and pid in growth else None,
            "mv_top_pct": round(top_pct(mv, pid), 1) if pid in mv else None,
            "sim1_top_pct": round(top_pct(c["sims"][1], pid), 1) if pid in c["sims"][1] else None,
            "sim2_top_pct": round(top_pct(c["sims"][2], pid), 1) if pid in c["sims"][2] else None,
            "excluded_def1": int(pid in c["wc"][1]),
            "excluded_def2": int(pid in c["wc"][2]),
        })
    return out


def summarize(rows: list[dict]) -> str:
    def stat(role, col):
        vals = [r[col] for r in rows if r.get("role") == role and r.get(col) is not None]
        if not vals:
            return "-", "-", "-"
        top10 = sum(v <= 10 for v in vals)
        return f"{statistics.median(vals):.1f}", f"{top10}/{len(vals)}", f"{len(vals)}"

    cols = [("mv_top_pct", "시장가치 순위"), ("sim1_top_pct", "유사도 (정의1: 시장가치 €50M)"),
            ("sim2_top_pct", "유사도 (정의2: 빅5 주전+CL)")]
    lines = ["# 골든 세트 검증 결과", "",
             "값은 '그 당시 같은 시즌·포지션 코호트에서 상위 몇 %였는가'(작을수록 좋음). "
             "양성은 작아야 하고, 대조군은 양성보다 커야(덜 추천돼야) 좋다.", "",
             "| 방식 | 양성 중앙값 | 양성 상위 10% 안 | 대조군 중앙값 | 대조군 상위 10% 안 |", "|---|---|---|---|---|"]
    for col, label in cols:
        pm, pt, _ = stat("positive", col)
        cm, ct, _ = stat("control", col)
        lines.append(f"| {label} | {pm} | {pt} | {cm} | {ct} |")
    ex1 = sum(r.get("excluded_def1", 0) for r in rows if r.get("role") == "positive")
    ex2 = sum(r.get("excluded_def2", 0) for r in rows if r.get("role") == "positive")
    npos = sum(1 for r in rows if r.get("role") == "positive" and r.get("in_cohort"))
    lines += ["", f"현재 추천기는 '이미 월클' 라벨 선수를 후보에서 뺀다. 양성 {npos}명 중 기준 시점에 이미 제외되는 선수: "
                  f"정의1 {ex1}명, 정의2 {ex2}명.", "",
              "## 선수별", "",
              "| 선수 | 구분 | 포지션 | 기준 시즌 | 당시 가치(€M) | 3년 내 최고(€M) | 배수 | 수준 상위% | 성장 상위% "
              "| 시장가치 상위% | 유사도1 상위% | 유사도2 상위% | 정의1 제외 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    fmt = lambda v, f="{:.1f}": "-" if v is None else f.format(v)
    for r in rows:
        if not r.get("in_cohort"):
            lines.append(f"| {r['name']} | {r['role']} | {r['pos_group']} | {r['base_season']} | 코호트 밖 |||||||||")
            continue
        lines.append(
            f"| {r['name']} | {r['role']} | {r['pos_group']} | {r['base_season']} | {fmt(r['value_at_base_m'])} | "
            f"{fmt(r['peak_3y_m'])} | {fmt(r['growth_3y'])} | {fmt(r['level_top_pct'])} | {fmt(r['growth_top_pct'])} | "
            f"{fmt(r['mv_top_pct'])} | {fmt(r['sim1_top_pct'])} | {fmt(r['sim2_top_pct'])} | "
            f"{'예' if r['excluded_def1'] else ''} |")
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
