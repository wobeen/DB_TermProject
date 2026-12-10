"""Small matplotlib charts for the search view's profile: market-value trend (area line) and season goals/assists."""

from __future__ import annotations

from datetime import datetime

import matplotlib.dates as mdates
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .. import logic, theme


def embed_figure(parent, *, height: int, width: int | None = None, figsize=(4, 2.4)):
    """흰 바탕 Figure 를 Tk 위젯으로. Tk 가 이미 물리 픽셀로 보고하므로 matplotlib 의 배율 보정은 끈다
    (켜 두면 위젯이 두 배로 커지고 그림이 절반만 그려진다)."""
    figure = Figure(figsize=figsize, dpi=100, facecolor=theme.CARD, constrained_layout=True)
    canvas = FigureCanvasTkAgg(figure, master=parent)
    widget = canvas.get_tk_widget()
    widget.unbind("<Map>")
    canvas._set_device_pixel_ratio(1)
    options = {"height": height, "highlightthickness": 0, "background": theme.CARD}
    if width:
        options["width"] = width
    widget.configure(**options)
    return figure, canvas


def _empty(ax, text, s):
    ax.set_axis_off()
    ax.text(0.5, 0.5, text, ha="center", va="center", transform=ax.transAxes, color=theme.MUTED, fontsize=9.5 * s)


class ValueTrendChart:
    """'시장가치 추이': 파란 선 + 옅은 면, 처음·최고·마지막 등 몇 점에만 금액을 적는다."""

    def __init__(self, parent, app, *, height: int):
        self.scale = max(1.0, app.dpi / 96.0)
        self.figure, self.canvas = embed_figure(parent, height=height)
        self.widget = self.canvas.get_tk_widget()
        self.labels: list[str] = []
        self.annotations: list = []
        self.canvas.mpl_connect("resize_event", lambda _e: self._fit_labels())

    def _fit_labels(self):
        """낮은 창에서 차트가 작아지면 값 라벨이 서로·선과 겹치므로 숨긴다 (점과 선은 그대로)."""
        roomy = self.figure.bbox.height >= 150 * self.scale
        for artist in self.annotations:
            artist.set_visible(roomy)

    def show(self, valuations):
        s = self.scale
        fig = self.figure
        fig.clear()
        ax = fig.subplots()
        theme.style_axes(ax, s)
        series = logic.valuation_series(valuations)
        self.labels, self.annotations = [], []
        if not series["dates"]:
            _empty(ax, "시장가치 기록 없음", s)
            self.canvas.draw_idle()
            return
        xs = [datetime.fromisoformat(d) for d in series["dates"]]
        ys = [v / 1e6 for v in series["values"]]
        ax.fill_between(xs, ys, color=theme.PRIMARY_AREA, linewidth=0, zorder=1)
        ax.plot(xs, ys, color=theme.PRIMARY, linewidth=2.0 * s, zorder=3, solid_capstyle="round")
        picks = logic.label_points(ys, 5)
        ax.scatter([xs[i] for i in picks], [ys[i] for i in picks], s=30 * s * s, color=theme.PRIMARY,
                   edgecolor=theme.WHITE, linewidth=1.2 * s, zorder=4)
        top = max(ys) or 1
        for i in picks:
            text = logic.eur(series["values"][i])
            self.labels.append(text)
            self.annotations.append(ax.annotate(
                text, (xs[i], ys[i]), xytext=(0, 7 * s), textcoords="offset points", ha="center", va="bottom",
                fontsize=8.5 * s, color=theme.INK, fontweight="bold" if i == len(ys) - 1 else "normal",
                annotation_clip=False))
        self._fit_labels()
        ax.set_ylim(0, top * 1.3)
        ax.yaxis.set_major_locator(MaxNLocator(4))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: logic.eur(v * 1e6) if v else "€0"))
        years = max(1, xs[-1].year - xs[0].year)
        ax.xaxis.set_major_locator(mdates.YearLocator(base=1 if years <= 6 else 2 if years <= 12 else 3))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        pad = (mdates.date2num(xs[-1]) - mdates.date2num(xs[0])) * 0.04 or 30
        ax.set_xlim(mdates.date2num(xs[0]) - pad, mdates.date2num(xs[-1]) + pad)
        self.canvas.draw_idle()


class SeasonBarsChart:
    """'시즌 기록': 시즌별 리그 득점(파랑)·도움(옅은 파랑) 묶음 막대와 막대 위 숫자."""

    def __init__(self, parent, app, *, height: int):
        self.scale = max(1.0, app.dpi / 96.0)
        self.figure, self.canvas = embed_figure(parent, height=height)
        self.widget = self.canvas.get_tk_widget()
        self.data: dict = {"seasons": [], "goals": [], "assists": []}

    def show(self, league_rows):
        s = self.scale
        fig = self.figure
        fig.clear()
        ax = fig.subplots()
        theme.style_axes(ax, s)
        self.data = data = logic.season_bars(league_rows)
        if not data["seasons"]:
            _empty(ax, "수록 리그 기록 없음", s)
            self.canvas.draw_idle()
            return
        xs = list(range(len(data["seasons"])))
        w = 0.36
        bars = (ax.bar([x - w / 2 for x in xs], data["goals"], w, color=theme.PRIMARY, zorder=3),
                ax.bar([x + w / 2 for x in xs], data["assists"], w, color=theme.SECONDARY, zorder=3))
        for group in bars:
            ax.bar_label(group, padding=2 * s, fontsize=8.5 * s, color=theme.INK)
        ax.set_xticks(xs, data["seasons"])
        ax.set_ylim(0, max(data["goals"] + data["assists"] + [1]) * 1.28)
        ax.yaxis.set_major_locator(MaxNLocator(4, integer=True))
        ax.set_xlim(-0.6, len(xs) - 0.4)
        self.canvas.draw_idle()
