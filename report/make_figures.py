"""Draws report/figures/er.png (ER diagram), perf.png (latency from bench/results/*.csv + v2 growth ranking from
bench/v2/results/*.json) and gui.png (search and career on top, undervalued tab below). For the Korean report it also draws
er_ko.png (Korean legend), latency_ko.png and growth_ko.png (the two perf panels, Korean labels, Malgun Gothic)."""
import csv, json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "figures"

# name: (col, row, layer, lines)   layer: C core, D derived, S service
T = {
 "competition": (0,0,"C",["PK competition_id","is_covered, is_big5","is_uefa_club"]),
 "club": (1,0,"C",["PK club_id","FK domestic_comp_id","is_stub"]),
 "player": (2,0,"C",["PK player_id","FK current_club_id","date_of_birth","pos_group (generated)"]),
 "game": (3,0,"C",["PK game_id","FK competition_id","FK home/away_club_id","season, date, goals"]),
 "appearance": (4,0,"C",["PK appearance_id","FK game_id, player_id","FK club_id, competition_id","minutes_played","UNIQUE(game,player)"]),
 "game_event": (5,0,"C",["PK game_event_id","FK game_id, club_id","type, minute","player(_in)_id (no FK)"]),
 "player_valuation": (0,1,"C",["PK (player_id, date)","FK player_id, club_id","market_value_eur"]),
 "player_season": (1,1,"D",["PK (player_id, season)","FK player_id, main_club_id","age, pos_group","league_minutes, onpitch_*"]),
 "player_season_metric": (2,1,"D",["PK (player_id, season,","   metric_code)","FK player_season (CASCADE)","FK metric_code; value"]),
 "metric (+metric_weight)": (3,1,"D",["PK metric_code","higher_is_better","min_minutes","weight: PK(pos_group,code)"]),
 "snapshot": (4,1,"D",["PK snapshot_id","name UNIQUE","as_of_date","built_at"]),
 "cohort_baseline": (5,1,"D",["PK (snapshot_id, pos_group,","   age, metric_code)","FK snapshot_id, metric_code","mean, std, n"]),
 "player_season_z": (0,2,"D",["PK (snapshot_id,player_id,","   season, metric_code)","FK snapshot, player_season,","   metric; z; age, pos_group*"]),
 "world_class_definition": (1,2,"D",["PK def_id","code UNIQUE","rule_type, thresholds"]),
 "world_class_label": (2,2,"D",["PK (snapshot_id,def_id,","   player_id)","FK snapshot, def, player","is_world_class"]),
 "app_user": (3,2,"S",["PK user_id","username UNIQUE","role CHECK scout|admin"]),
 "watchlist": (4,2,"S",["PK (user_id, player_id)","FK app_user, player","memo"]),
 "scouting_note": (5,2,"S",["PK note_id","FK user_id, player_id","rating 1..5, body"]),
 "recommendation_run": (0,3,"S",["PK run_id","FK user_id, snapshot_id,","   def_id","method, pos_group, params"]),
 "recommendation_item": (1,3,"S",["PK (run_id, rank)","FK run_id, player_id","score, wc_neighbors"]),
 "recommendation_evidence": (2,3,"S",["PK (run_id,player_id,","   neighbor,season)","FK item, neighbor_player_id","distance"]),
 "backtest_result": (3,3,"S",["PK (run_id,outcome_snap,k)","FK run_id, snapshot_id","hits, precision, recall"]),
}
EDGES = [("club","competition"),("player","club"),("game","competition"),("game","club"),
 ("appearance","game"),("appearance","player"),("game_event","game"),("player_valuation","player"),
 ("player_season","player"),("player_season_metric","player_season"),("player_season_metric","metric (+metric_weight)"),
 ("cohort_baseline","snapshot"),("player_season_z","snapshot"),("player_season_z","player_season"),
 ("world_class_label","snapshot"),("world_class_label","world_class_definition"),("world_class_label","player"),
 ("watchlist","app_user"),("watchlist","player"),("scouting_note","app_user"),("scouting_note","player"),
 ("recommendation_run","app_user"),("recommendation_run","snapshot"),("recommendation_run","world_class_definition"),
 ("recommendation_item","recommendation_run"),("recommendation_evidence","recommendation_item"),
 ("backtest_result","recommendation_run"),("backtest_result","snapshot")]
COL = {"C": "#dbe7f5", "D": "#dff0d8", "S": "#fbe5cf"}
EDGE = {"C": "#3b6ea5", "D": "#4a8f3a", "S": "#c77a24"}
W, H0, LH = 1.02, 0.25, 0.15


ER_LEGEND = {
    "en": ("Core (raw, 3NF)", "Derived (snapshot-keyed)", "Service", "arrow = FK (child -> parent)",
           "* denormalized; game_lineup,\ntransfer omitted"),
    "ko": ("원천 계층 (정규화, 3NF)", "파생 계층 (스냅샷 키)", "서비스 계층", "화살표 = FK (자식 → 부모)",
           "* 비정규화 열. game_lineup,\ntransfer는 생략"),
}
KO_FONT = "Malgun Gothic"


def er(lang="en"):
    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    ax.set_xlim(-0.05, 7.25); ax.set_ylim(-0.1, 4.7); ax.axis("off")
    pos = {}
    for n, (c, r, l, lines) in T.items():
        h = H0 + LH * len(lines) + 0.06
        pos[n] = (c * 1.2, 4.6 - r * 1.22 - h, h)
    def edge_pt(box, tx, ty):
        x, y, h = box; cx, cy = x + W / 2, y + h / 2
        dx, dy = tx - cx, ty - cy
        t = min((W / 2) / abs(dx) if dx else 1e9, (h / 2) / abs(dy) if dy else 1e9)
        return cx + dx * t, cy + dy * t
    for a, b in EDGES:
        ca = (pos[a][0] + W / 2, pos[a][1] + pos[a][2] / 2); cb = (pos[b][0] + W / 2, pos[b][1] + pos[b][2] / 2)
        p0 = edge_pt(pos[a], *cb); p1 = edge_pt(pos[b], *ca)
        ax.annotate("", xy=p1, xytext=p0, zorder=2,
                    arrowprops=dict(arrowstyle="-|>", color="#555555", lw=0.6, shrinkA=0, shrinkB=0, mutation_scale=5))
    for n, (c, r, l, lines) in T.items():
        x, y, h = pos[n]
        ax.add_patch(FancyBboxPatch((x, y), W, h, boxstyle="round,pad=0.0,rounding_size=0.03",
                                    fc=COL[l], ec=EDGE[l], lw=0.8, zorder=3))
        ax.text(x + 0.04, y + h - 0.04, n, fontsize=(4.0 if len(n) > 20 else 4.7), fontweight="bold", va="top", zorder=4)
        for i, t in enumerate(lines):
            ax.text(x + 0.04, y + h - H0 + 0.05 - i * LH, t, fontsize=4.1, va="top", zorder=4,
                    fontweight="bold" if t.startswith("PK") else "normal")
    leg = ER_LEGEND[lang]
    kw = {"family": KO_FONT} if lang == "ko" else {}
    ax.text(7.2, 0.55, leg[0], color=EDGE["C"], fontsize=6, ha="right", fontweight="bold", **kw)
    ax.text(7.2, 0.38, leg[1], color=EDGE["D"], fontsize=6, ha="right", fontweight="bold", **kw)
    ax.text(7.2, 0.21, leg[2], color=EDGE["S"], fontsize=6, ha="right", fontweight="bold", **kw)
    ax.text(7.2, 0.04, leg[3], fontsize=5.2, ha="right", **kw)
    ax.text(7.2, 0.80, leg[4], fontsize=4.8, ha="right", va="bottom", **kw)
    fig.savefig(OUT / ("er.png" if lang == "en" else "er_ko.png"), dpi=300, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


# The report's design system = the GUI's matchday-kit palette (scouting/gui/theme.py).
KIT = {"turf": "#1F4D3A", "turf2": "#2F7A57", "ink": "#1C2B24", "muted": "#58675F", "rule": "#CBD5CE",
       "yellow": "#F2C230", "youth": "#A9C7B5"}
KIT_RC = {"font.family": "Calibri", "text.color": KIT["ink"], "axes.labelcolor": KIT["ink"],
          "axes.titlecolor": KIT["turf"], "axes.edgecolor": KIT["muted"], "xtick.color": KIT["muted"],
          "ytick.color": KIT["muted"], "legend.frameon": False, "axes.titleweight": "bold"}


def perf():
    with plt.rc_context(KIT_RC):
        _perf_draw()


def _perf_draw():
    summ = list(csv.DictReader(open(ROOT / "bench/results/query_summary.csv")))
    v2 = ROOT / "bench/v2/results"
    final = json.load(open(v2 / "final_mv.json", encoding="utf-8"))["test"]["agg"]["all"]
    base = {m: d["agg"]["all"] for m, d in
            json.load(open(v2 / "baselines_val_test_rerun.json", encoding="utf-8"))["test"].items()}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.4, 2.35), gridspec_kw={"width_ratios": [1.15, 1]})
    qs = ["Q1", "Q2", "Q3"]; cfg = ["B1", "B2", "P"]
    colr = {"B1": KIT["rule"], "B2": KIT["youth"], "P": KIT["turf"]}
    for i, c in enumerate(cfg):
        vals = [float(next(r for r in summ if r["query"] == q and r["config"] == c)["median_ms"]) for q in qs]
        xs = [j + (i - 1) * 0.27 for j in range(3)]
        a1.bar(xs, vals, 0.26, color=colr[c], label=c)
        for x, v in zip(xs, vals):
            a1.text(x, v * 1.12, f"{v:,.1f}" if v < 100 else f"{v:,.0f}", ha="center", fontsize=5.5)
    a1.set_yscale("log"); a1.set_ylim(0.1, 3e4); a1.set_xticks(range(3))
    a1.set_xticklabels(["Q1 season history", "Q2 cohort percentile", "Q3 k-NN (k=10)"], fontsize=6.5)
    a1.set_ylabel("median latency (ms, log)", fontsize=6.5); a1.tick_params(axis="y", labelsize=6)
    a1.legend(fontsize=6, ncol=3, loc="upper right"); a1.set_title("(a) Query latency", fontsize=7.5)
    ms = [("v2\n(growth)", final), ("cheapest\nfirst", base["mv_asc"]), ("random", base["random"]),
          ("highest value\nfirst", base["mv_desc"])]
    for i, (key, lab, col) in enumerate((("growth_rho", "Spearman ρ", KIT["turf"]), ("growth_p10", "P@10", KIT["yellow"]))):
        xs = [j + (i - 0.5) * 0.38 for j in range(len(ms))]
        vals = [m[1][key] for m in ms]
        a2.bar(xs, vals, 0.36, color=col, label=lab)
        for x, v in zip(xs, vals):
            a2.text(x, v + (0.008 if v >= 0 else -0.032), f"{v:.3f}", ha="center", fontsize=5.5)
    a2.axhline(0, color=KIT["muted"], lw=0.6)
    a2.set_xticks(range(len(ms))); a2.set_xticklabels([m[0] for m in ms], fontsize=6.5)
    a2.set_ylabel("test, mean over 28 cohorts", fontsize=6.5); a2.tick_params(axis="y", labelsize=6)
    a2.set_ylim(-0.26, 0.36); a2.legend(fontsize=6, ncol=2, loc="upper right")
    a2.set_title("(b) Growth ranking (v2 validator, test)", fontsize=7.5)
    for a in (a1, a2):
        for s in ("top", "right"):
            a.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "perf.png", dpi=300); plt.close(fig)


def perf_ko():
    """Korean copies of the two perf.png panels as separate figures (same sources), for report_ko.md."""
    summ = list(csv.DictReader(open(ROOT / "bench/results/query_summary.csv")))
    v2 = ROOT / "bench/v2/results"
    final = json.load(open(v2 / "final_mv.json", encoding="utf-8"))["test"]["agg"]["all"]
    base = {m: d["agg"]["all"] for m, d in
            json.load(open(v2 / "baselines_val_test_rerun.json", encoding="utf-8"))["test"].items()}
    with plt.rc_context({"font.family": KO_FONT, "axes.unicode_minus": False}):
        fig, a1 = plt.subplots(figsize=(6.4, 2.9))
        qs = ["Q1", "Q2", "Q3"]; cfg = ["B1", "B2", "P"]
        colr = {"B1": "#9aa5b1", "B2": "#4c78a8", "P": "#e45756"}
        lab = {"B1": "B1 원천 재계산, 인덱스 없음", "B2": "B2 원천 재계산 + 인덱스", "P": "P 파생 테이블 + 인덱스"}
        for i, c in enumerate(cfg):
            vals = [float(next(r for r in summ if r["query"] == q and r["config"] == c)["median_ms"]) for q in qs]
            xs = [j + (i - 1) * 0.27 for j in range(3)]
            a1.bar(xs, vals, 0.26, color=colr[c], label=lab[c])
            for x, v in zip(xs, vals):
                a1.text(x, v * 1.12, f"{v:,.2f}", ha="center", fontsize=6.5)
        a1.set_yscale("log"); a1.set_ylim(0.1, 3e5); a1.set_xticks(range(3))
        a1.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,g}"))
        a1.set_xticklabels(["Q1 시즌별 기록", "Q2 동나이대 백분위", "Q3 유사 선수 k-NN (k=10)"], fontsize=8)
        a1.set_ylabel("중앙값 지연 시간 (ms, 로그 축)", fontsize=8); a1.tick_params(axis="y", labelsize=7)
        a1.legend(fontsize=7, ncol=3, loc="upper center", frameon=False)
        fig.tight_layout(); fig.savefig(OUT / "latency_ko.png", dpi=300); plt.close(fig)

        fig, a2 = plt.subplots(figsize=(6.4, 2.7))
        ms = [("v2 성장 점수\n(S2+S3)", final), ("싼 선수 순\n(시장가치 오름차순)", base["mv_asc"]),
              ("무작위\n(시드 10개 평균)", base["random"]), ("비싼 선수 순\n(시장가치 내림차순)", base["mv_desc"])]
        for i, (key, lab2, col) in enumerate((("growth_rho", "Spearman ρ", "#4c78a8"), ("growth_p10", "P@10", "#f58518"))):
            xs = [j + (i - 0.5) * 0.38 for j in range(len(ms))]
            vals = [m[1][key] for m in ms]
            a2.bar(xs, vals, 0.36, color=col, label=lab2)
            for x, v in zip(xs, vals):
                a2.text(x, v + (0.008 if v >= 0 else -0.032), f"{v:.3f}", ha="center", fontsize=7)
        a2.axhline(0, color="#555", lw=0.6)
        a2.set_xticks(range(len(ms))); a2.set_xticklabels([m[0] for m in ms], fontsize=7.5)
        a2.set_ylabel("test 코호트 28개 평균", fontsize=8); a2.tick_params(axis="y", labelsize=7)
        a2.set_ylim(-0.26, 0.36); a2.legend(fontsize=7.5, ncol=2, loc="upper right", frameon=False)
        for a in (a1, a2):
            for s in ("top", "right"):
                a.spines[s].set_visible(False)
        fig.tight_layout(); fig.savefig(OUT / "growth_ko.png", dpi=300); plt.close(fig)


def gui():
    """Compose the Tkinter figure: search and career on top, undervalued-prospects tab centred below (each panel at
    half the text width, so the screenshot text stays legible in print)."""
    from PIL import Image
    a, b, c = (Image.open(OUT / f).convert("RGB") for f in ("gui_search.png", "gui_career.png", "gui_undervalued.png"))
    gap = 40
    w = a.width + b.width + gap
    out = Image.new("RGB", (w, max(a.height, b.height) + gap + c.height), "white")
    out.paste(a, (0, 0)); out.paste(b, (a.width + gap, 0))
    out.paste(c, ((w - c.width) // 2, max(a.height, b.height) + gap))
    out = out.resize((out.width // 2, out.height // 2), Image.LANCZOS)
    out.save(OUT / "gui.png", optimize=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); er(); perf(); gui(); er("ko"); perf_ko(); print("ok")
