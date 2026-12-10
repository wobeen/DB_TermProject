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


# The report's design system = the GUI's "SCOUT NOTE" tokens (scouting/gui/theme.py): PRIMARY, PRIMARY_HOVER,
# SECONDARY, INK, MUTED, BORDER_STRONG.
KIT = {"primary": "#1A56DB", "primary2": "#1747B8", "secondary": "#9EC5FE", "ink": "#0F172A", "muted": "#64748B",
       "rule": "#CBD5E1"}
KIT_RC = {"font.family": "Calibri", "text.color": KIT["ink"], "axes.labelcolor": KIT["ink"],
          "axes.titlecolor": KIT["primary"], "axes.edgecolor": KIT["muted"], "xtick.color": KIT["muted"],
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
    colr = {"B1": KIT["rule"], "B2": KIT["secondary"], "P": KIT["primary"]}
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
    for i, (key, lab, col) in enumerate((("growth_rho", "Spearman ρ", KIT["primary"]), ("growth_p10", "P@10", KIT["secondary"]))):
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


# ---------------------------------------------------------------- report diagrams (kit palette, Calibri)
# Each diagram is drawn at its printed size (figure width = text width x the report's w=), so 7.5 pt here is
# 7.5 pt on paper.
TEXT_W_IN = 17.0 / 2.54
BAND = {"core": "#F1F5F9", "derived": "#E8F0FE", "service": "#F8FAFC"}   # theme HOVER, PRIMARY_FILL, ZEBRA


def _box(ax, x, y, w, h, text, fill="white", edge=None, color=None, size=7.5, bold=False, ha="center", lw=0.8):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.6", fc=fill,
                                ec=edge or KIT["primary"], lw=lw))
    tx = x + w / 2 if ha == "center" else x + 1.0
    ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=size, color=color or KIT["ink"],
            fontweight="bold" if bold else "normal", linespacing=1.25)


def _arrow(ax, x0, y0, x1, y1, label=None, color=None, dashed=False, lx=0.0, ly=0.0):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=color or KIT["primary"], lw=1.0, mutation_scale=8,
                                linestyle="--" if dashed else "-", shrinkA=0, shrinkB=0))
    if label:
        ax.text((x0 + x1) / 2 + lx, (y0 + y1) / 2 + ly, label, ha="center", va="center", fontsize=7,
                color=KIT["muted"], style="italic")


def _canvas(w_frac, h_in, xmax, ymax):
    fig, ax = plt.subplots(figsize=(TEXT_W_IN * w_frac, h_in))
    ax.set_xlim(0, xmax); ax.set_ylim(0, ymax); ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1)
    return fig, ax


def arch():
    """Architecture and data flow: three layer bands, raw CSV to front ends."""
    with plt.rc_context(KIT_RC):
        fig, ax = _canvas(1.0, 2.3, 100, 40)
        bands = (("core", 27.5, 12, "CORE LAYER  ·  raw, normalized"),
                 ("derived", 14.5, 12.5, "DERIVED LAYER  ·  aggregated once"),
                 ("service", 0.5, 13.5, "SERVICE LAYER  ·  one place for application SQL"))
        for key, y, h, title in bands:
            ax.add_patch(FancyBboxPatch((0.3, y), 99.4, h, boxstyle="round,pad=0,rounding_size=0.8",
                                        fc=BAND[key], ec="#E2E8F0", lw=0.6))   # theme BORDER
            ax.text(1.2, y + h - 1.4, title, fontsize=7, color=KIT["primary"], fontweight="bold", va="top")
        _box(ax, 2, 28.5, 20, 6.5, "transfermarkt-datasets\nCSV, CC0, 2026-07-06", fill="white", edge=KIT["muted"])
        _box(ax, 33, 28.2, 64, 7.2, "9 core tables: player, game, appearance, game_event,\n"
             "player_valuation, ...   ·   CHECK, FK and STRICT constraints", fill="white")
        _arrow(ax, 22, 31.75, 33, 31.75, "load", ly=1.4)
        _box(ax, 2, 15.3, 37, 7.2, "per season: player_season,\nplayer_season_metric (11 metrics)", fill="white")
        _box(ax, 50, 15.3, 47, 7.2, "per snapshot (as_of): cohort_baseline, player_season_z,\n"
             "world_class_label, player_season_partial (winter)", fill="white")
        _arrow(ax, 33, 28.2, 20.5, 22.5, "derive", lx=5, ly=0.6)
        _arrow(ax, 39, 18.9, 50, 18.9, "build_snapshot", ly=1.4)
        _box(ax, 2, 2.0, 25, 8.0, "service tables: users, watchlists,\nnotes, recommendation runs",
             fill="white", edge=KIT["muted"])
        _box(ax, 33, 2.0, 25, 8.0, "Python service package\nall application SQL; snapshot\nqueries via *_asof views",
             fill=KIT["primary"], edge=KIT["primary"], color="white", bold=True)
        _box(ax, 64, 6.4, 33, 4.6, "CLI (Korean): scout + admin menus", fill="white")
        _box(ax, 64, 1.0, 33, 4.6, "GUI (read-only, no SQL): 4 sidebar pages", fill="white")
        _arrow(ax, 73, 15.3, 52, 10.0, "reads", lx=3)
        _arrow(ax, 33, 6.0, 27, 6.0)
        _arrow(ax, 58, 7.2, 64, 8.7); _arrow(ax, 58, 4.8, 64, 3.3)
        fig.savefig(OUT / "arch.png", dpi=300); plt.close(fig)


def leak():
    """Leak-free evaluation on one time axis: visible seasons, the neighbour rule and the date split."""
    with plt.rc_context(KIT_RC):
        fig, ax = plt.subplots(figsize=(TEXT_W_IN, 1.8))
        x0, x1, asof = 2013.6, 2026.4, 2021.0
        ax.set_xlim(x0, x1); ax.set_ylim(-0.6, 5.3)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.set_yticks([]); ax.set_xticks(range(2014, 2027)); ax.tick_params(axis="x", labelsize=7)
        lab = dict(fontsize=7.5, va="center")
        for a, b, name, fc, tc in ((2015, 2018, "train 2015-17", KIT["rule"], KIT["ink"]),
                                   (2018, 2020, "validation 2018-19", KIT["secondary"], KIT["ink"]),
                                   (2020, 2024, "test 2020-23", KIT["primary"], "white")):
            ax.add_patch(plt.Rectangle((a, 4.3), b - a, 0.6, fc=fc, ec="white", lw=1))
            ax.text((a + b) / 2, 4.6, name, ha="center", color=tc, fontweight="bold", **lab)
        ax.text(2014.95, 4.6, "bases split by as_of", ha="right", color=KIT["muted"], **{**lab, "fontsize": 7})
        for a in (2017.5, 2018.5, 2019.5):
            ax.add_patch(plt.Rectangle((a, 3.1), 0.97, 0.55, fc=KIT["primary2"], ec="white"))
        ax.add_patch(plt.Rectangle((2020.5, 3.1), asof - 2020.5, 0.55, fc=KIT["secondary"], ec=KIT["primary2"],
                                   hatch="////", lw=0.6))
        ax.add_patch(plt.Rectangle((asof, 3.1), 0.5, 0.55, fc="white", ec=KIT["rule"], ls="--", lw=0.8))
        ax.text(2017.45, 3.38, "completed seasons", ha="right", **lab)
        ax.text(asof + 0.6, 3.38, "partial season: only games before as_of", ha="left", **lab)
        ax.add_patch(plt.Rectangle((2017.5, 1.85), 3.0, 0.5, fc=KIT["primary"]))
        ax.text(2017.42, 2.1, "past base", ha="right", **lab)
        ax.text(2020.6, 2.1, "3-year window closed before as_of: neighbour allowed", ha="left",
                color=KIT["primary"], fontweight="bold", **lab)
        ax.add_patch(plt.Rectangle((2019.5, 0.6), 3.0, 0.5, fc="white", ec=KIT["muted"], hatch="xxxx", lw=0.6))
        ax.text(2019.42, 0.85, "past base", ha="right", **lab)
        ax.text(2022.6, 0.85, "window still open: excluded", ha="left", color=KIT["muted"], fontweight="bold", **lab)
        ax.axvline(asof, color=KIT["ink"], lw=1.6, zorder=0)
        ax.text(asof, -0.35, "as_of", ha="center", va="center", fontsize=7.5, fontweight="bold", color="white",
                bbox=dict(fc=KIT["ink"], ec="none", pad=1.5))
        fig.tight_layout(pad=0.3)
        fig.savefig(OUT / "leak.png", dpi=300); plt.close(fig)


def v2flow():
    """v2 ranking pipeline: signals, the three scores, the two rankings."""
    with plt.rc_context(KIT_RC):
        fig, ax = _canvas(1.0, 1.75, 100, 30)
        _box(ax, 0.5, 6.5, 21, 21.5, "Signals before as_of\n(cohort percentiles)\n\nplaying time · league level\n"
             "output · value & trend\nage", fill=KIT["primary"], color="white")
        rows = (("S1  explanatory score\nweighted sum of 6 signal groups", 21.5),
                ("S2  trajectory neighbours\n3-year outcome of the 25 most similar past players", 14.0),
                ("S3  undervaluation gap\nvalue of similar performers − own value", 6.5))
        for text, y in rows:
            _box(ax, 27, y, 45, 6.4, text, fill="white", ha="left")
            _arrow(ax, 21.5, 17.25, 27, y + 3.2)
        _box(ax, 78, 10.5, 21.5, 7.5, "GROWTH ranking\nrank average of S2 + S3", fill=KIT["primary"],
             color="white", bold=True)
        _box(ax, 78, 0.4, 21.5, 5.6, "LEVEL ranking\nmarket value (validation)", fill="white")
        _box(ax, 78, 22.2, 21.5, 5.0, "reasons in the GUI", fill="white", edge=KIT["muted"], color=KIT["muted"])
        _arrow(ax, 72, 17.2, 78, 15.2); _arrow(ax, 72, 9.7, 78, 13.0)
        _arrow(ax, 72, 24.7, 78, 24.7, dashed=True, color=KIT["muted"])
        ax.plot([11, 11], [6.5, 3.2], color=KIT["muted"], lw=1.0)
        _arrow(ax, 11, 3.2, 78, 3.2, "market value", color=KIT["muted"], ly=1.2)
        fig.savefig(OUT / "v2flow.png", dpi=300); plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); er(); perf(); gui(); arch(); leak(); v2flow(); er("ko"); perf_ko(); print("ok")
