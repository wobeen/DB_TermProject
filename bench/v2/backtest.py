"""v2 보정·평가 하니스. 검증기(bench/v2/validator.py)는 고정, 여기서는 가중치 보정과 실행만 한다.

사용:
  python bench/v2/backtest.py baselines --splits train,val          # results/baselines_<splits>.json
  python bench/v2/backtest.py run --config bench/v2/configs/iter0_s1.json --splits train,val
  python bench/v2/backtest.py golden --config ...                    # 골든 요약 한 줄만
산출: bench/v2/results/<tag>.json (설정, 학습 가중치, 분할별 지표, 코호트별 지표, 골든 요약)

규칙
- S1 가중치는 train 코호트에서만 보정한다(level: level_hit, growth: 코호트 내 로그 성장 백분위와의 Spearman).
- 골든 세트(bench/golden_players.csv)는 점검용이다. 가중치나 반복 결정에 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import validator as V  # noqa: E402
from scouting.db import connect  # noqa: E402
from scouting.services import prospects as P  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
N_SEEDS = 10


# ---------------------------------------------------------------- 공통
def load_config(path: str) -> P.Config:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("s2_vector", "s3_vector"):
        if k in d:
            d[k] = tuple(d[k])
    if "blocks" in d:
        d["blocks"] = {b: tuple(v) for b, v in d["blocks"].items()}
    return P.Config(**{k: v for k, v in d.items() if not k.startswith("_")})


def train_rows(ctx: P.Context, cfg: P.Config, cutoff: str):
    lvl, grw = [], []
    for c in V.cohorts(ctx.conn, "train"):
        recs = ctx.feats(c["snapshot_id"])[c["pos"]]
        oc = ctx.outcome(c["snapshot_id"], c["pos"], cutoff)
        gp = P.percentile({p: o["log_growth"] for p, o in oc.items() if o["log_growth"] is not None})
        for r in recs:
            bv = P._block_values(r, cfg.blocks)
            o = oc[r["player_id"]]
            if o["peak"] is not None:
                lvl.append((bv, float(o["level_hit"])))
            if o["log_growth"] is not None:
                grw.append((bv, gp[r["player_id"]]))
    return lvl, grw


def fit(ctx: P.Context, cfg: P.Config, cutoff: str) -> P.Config:
    """train 코호트로 S1 가중치를 보정한다. growth 의 value 블록은 의도적으로 음수 허용(싼 선수 = 성장 여지).

    cfg.s1_fit == 'rolling' 이면 여기서는 보정하지 않는다(평가 기준점마다 prospects.rolling_s1_weights).
    static 보정은 2020-07-01 까지 끝나는 train 결과를 val/test 기준점에도 써서 미래 정보가 섞인다(구 결과).
    """
    if cfg.s1_fit == "rolling":
        cfg.w_level, cfg.w_growth = {}, {}
        return cfg
    lvl, grw = train_rows(ctx, cfg, cutoff)
    cfg.w_level = P.fit_s1_weights(lvl, power=cfg.w_power)
    cfg.w_growth = P.fit_s1_weights(grw, allow_negative=("value",), power=cfg.w_power)
    return cfg


def n_params(cfg: P.Config) -> int:
    """학습/선택 파라미터 수: S1 가중치(0 이 아닌 것도 0 인 것도 보정 결과이므로 전부) + 쓰는 k 값."""
    n = 0
    methods = cfg.level_method.split("+") + cfg.growth_method.split("+")
    nw = len(cfg.blocks) if cfg.s1_fit == "rolling" else None  # rolling: 기준점마다 블록 수만큼 다시 보정
    if "s1" in cfg.level_method.split("+"):
        n += nw if nw is not None else len(cfg.w_level)
    if "s1" in cfg.growth_method.split("+"):
        n += nw if nw is not None else len(cfg.w_growth)
    n += int("s2" in methods) + int("s3" in methods)
    return n


def evaluate(ctx: P.Context, cfg: P.Config, split: str, cutoff: str) -> dict:
    rows = []
    for c in V.cohorts(ctx.conn, split):
        oc = ctx.outcome(c["snapshot_id"], c["pos"], cutoff)
        sc = P.score_cohort(ctx, c["snapshot_id"], c["pos"], cfg)
        rows.append({**c, **V.cohort_metrics(oc, sc["level"], sc["growth"])})
    return {"agg": V.aggregate(rows), "cohorts": rows}


# ---------------------------------------------------------------- 기준선
def _mean_rows(rows_list: list[list[dict]]) -> list[dict]:
    """시드별 코호트 지표를 코호트별로 평균."""
    out = []
    for group in zip(*rows_list):
        base = dict(group[0])
        for m in V.METRICS:
            vals = [g[m] for g in group if g[m] is not None]
            base[m] = sum(vals) / len(vals) if vals else None
        out.append(base)
    return out


def _v1_scores(conn, c: dict) -> dict[int, dict[int, float]]:
    import golden
    from scouting.services.knn import knn
    from scouting.services.recommend import _sim_score
    s = int(c["as_of"][:4]) - 1
    out = {}
    for d in golden.DEFS:
        nb = knn(conn, golden.COHORT_SQL, snapshot_id=c["snapshot_id"], base_season=s, pos_group=c["pos"],
                 k=golden.K, pool_max_season=s - golden.POOL_LAG, def_id=d,
                 params={"min_minutes": golden.MIN_MINUTES, "max_age": golden.MAX_AGE})
        out[d] = {p: _sim_score(n) for p, n in nb.items()}
    return out


def baselines(ctx: P.Context, split: str, cutoff: str) -> dict:
    res: dict[str, list] = {"random": [], "mv_desc": [], "mv_asc": [], "v1_def1": [], "v1_def2": []}
    seeds: list[list[dict]] = [[] for _ in range(N_SEEDS)]
    for c in V.cohorts(ctx.conn, split):
        recs = ctx.feats(c["snapshot_id"])[c["pos"]]
        oc = ctx.outcome(c["snapshot_id"], c["pos"], cutoff)
        ids = sorted(r["player_id"] for r in recs)
        for sd in range(N_SEEDS):
            rng = random.Random(f"{sd}:{c['name']}:{c['pos']}")
            rs = {p: rng.random() for p in ids}
            seeds[sd].append({**c, **V.cohort_metrics(oc, rs, rs)})
        v0 = {r["player_id"]: r["v0"] for r in recs}
        desc = {p: (None if v is None else float(v)) for p, v in v0.items()}
        asc = {p: (None if v is None else -float(v)) for p, v in v0.items()}
        res["mv_desc"].append({**c, **V.cohort_metrics(oc, desc, desc)})
        res["mv_asc"].append({**c, **V.cohort_metrics(oc, asc, asc)})
        if c["kind"] == "summer":
            v1 = _v1_scores(ctx.conn, c)
            res["v1_def1"].append({**c, **V.cohort_metrics(oc, v1[1], v1[1])})
            res["v1_def2"].append({**c, **V.cohort_metrics(oc, v1[2], v1[2])})
    res["random"] = _mean_rows(seeds)
    return {k: {"agg": V.aggregate(v), "cohorts": v} for k, v in res.items()}


# ---------------------------------------------------------------- 골든 (점검 전용)
def golden_rows(conn) -> list[dict]:
    """bench/golden.py 의 evaluate 결과(기준점·코호트 판정)를 한 번 계산해 캐시한다."""
    path = RESULTS / "golden_rows.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    import golden
    rows = golden.evaluate(conn)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def golden_summary(ctx: P.Context, cfg: P.Config) -> dict:
    """골든 선수별 v2 점수의 코호트 내 상위 %(golden.top_pct, golden._chosen 과 같은 코드 경로)."""
    import golden
    rows = golden._chosen(golden_rows(ctx.conn))
    sid_by = {r["as_of_date"]: r["snapshot_id"] for r in ctx.conn.execute(
        "SELECT snapshot_id, as_of_date FROM snapshot WHERE name LIKE 'bt%' OR name LIKE 'w%'")}
    out = []
    for r in rows:
        if not r.get("in_cohort"):
            continue
        sid = sid_by[r["as_of"]]
        sc = P.score_cohort(ctx, sid, r["pos_group"], cfg)
        pid = int(r["player_id"])
        out.append({"name": r["name"], "role": r["role"], "note": r.get("note", ""), "base": r["base"],
                    "as_of": r["as_of"], "mv_top_pct": r.get("mv_top_pct"),
                    "level_top_pct": golden.top_pct(sc["level"], pid),
                    "growth_top_pct": golden.top_pct(sc["growth"], pid)})

    def med(role, col, pred=lambda r: True):
        v = [r[col] for r in out if r["role"] == role and r[col] is not None and pred(r)]
        return (round(statistics.median(v), 1), sum(x <= 10 for x in v), len(v)) if v else (None, 0, 0)

    und = lambda r: "undervalued" in (r["note"] or "")  # noqa: E731
    s = {"pos_level": med("positive", "level_top_pct"), "ctl_level": med("control", "level_top_pct"),
         "pos_growth": med("positive", "growth_top_pct"), "ctl_growth": med("control", "growth_top_pct"),
         "und_growth": med("positive", "growth_top_pct", und), "und_level": med("positive", "level_top_pct", und),
         "pos_mv": med("positive", "mv_top_pct"), "ctl_mv": med("control", "mv_top_pct"),
         "und_mv": med("positive", "mv_top_pct", und), "players": out}
    s["line"] = (f"golden (chosen bases): level score positives median top {s['pos_level'][0]}% "
                 f"({s['pos_level'][1]}/{s['pos_level'][2]} in top 10%), controls {s['ctl_level'][0]}% "
                 f"({s['ctl_level'][1]}/{s['ctl_level'][2]}); growth score positives {s['pos_growth'][0]}%, "
                 f"undervalued cases {s['und_growth'][0]}% ({s['und_growth'][1]}/{s['und_growth'][2]}), "
                 f"controls {s['ctl_growth'][0]}% | market value: positives {s['pos_mv'][0]}%, "
                 f"undervalued {s['und_mv'][0]}%, controls {s['ctl_mv'][0]}%")
    return s


# ---------------------------------------------------------------- 출력
def fmt_agg(agg: dict) -> str:
    def f(v):
        return "-" if v is None else f"{v:.3f}"
    lines = []
    for kind in ("summer", "winter", "all"):
        a = agg[kind]
        lines.append(f"{kind:6s} levelAP {f(a['level_ap'])} P@10 {f(a['level_p10'])} | "
                     f"growth rho {f(a['growth_rho'])} P@10 {f(a['growth_p10'])}  "
                     f"(n {a['level_ap_n']}/{a['growth_rho_n']})")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("run", "baselines", "golden"))
    ap.add_argument("--config")
    ap.add_argument("--splits", default="train,val")
    ap.add_argument("--tag")
    ap.add_argument("--db")
    ap.add_argument("--no-golden", action="store_true")
    args = ap.parse_args(argv)
    conn = connect(args.db)
    ctx = P.Context(conn)
    cutoff = V.max_valuation_date(conn)
    splits = args.splits.split(",")
    RESULTS.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    if args.cmd == "baselines":
        out = {sp: baselines(ctx, sp, cutoff) for sp in splits}
        tag = args.tag or f"baselines_{'_'.join(splits)}"
        for sp in splits:
            for name, r in out[sp].items():
                print(f"== {sp} {name}\n{fmt_agg(r['agg'])}")
    else:
        cfg = fit(ctx, load_config(args.config), cutoff)
        tag = args.tag or Path(args.config).stem
        out = {"config": cfg.to_json(), "n_params": n_params(cfg)}
        print(f"config {tag}: level={cfg.level_method} growth={cfg.growth_method} params={out['n_params']}")
        print("w_level", {k: round(v, 3) for k, v in cfg.w_level.items()})
        print("w_growth", {k: round(v, 3) for k, v in cfg.w_growth.items()})
        if args.cmd == "run":
            for sp in splits:
                out[sp] = evaluate(ctx, cfg, sp, cutoff)
                print(f"== {sp}\n{fmt_agg(out[sp]['agg'])}")
        if cfg.s1_fit == "rolling":
            out["rolling_weights"] = {a: {"level": wl, "growth": wg, "fit_bases": [
                sn["name"] for sn in P.s1_fit_bases(ctx, a, cfg.fit_max_as_of)]}
                for (_, a, *_), (wl, wg) in sorted(ctx.__dict__.get("_s1w", {}).items())}
        if not args.no_golden:
            out["golden"] = golden_summary(ctx, cfg)
            print(out["golden"]["line"])
    print(f"({time.perf_counter() - t0:.1f}s)")
    (RESULTS / f"{tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
