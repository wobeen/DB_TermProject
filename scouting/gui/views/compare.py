"""선수 비교 탭: 2~4명의 시장가치 흐름(나이/연도 기준), 요약 표, 나이별 리그 출전 표.

GUI 에는 SQL 이 없다. 자료는 scouting.services.compare.compare_players 가 돌려준다(작업 스레드의 연결에서).
"""

from __future__ import annotations

import time
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import matplotlib.dates as mdates
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from scouting.services import compare, players
from .. import logic, theme
from ..common import clear_tree, make_tree
from ..components import ActionButton, Card, SearchField
from ..widgets import Autocomplete

HOVER_RADIUS = 40          # 논리 px: 이보다 먼 점에는 툴팁을 띄우지 않는다


def _num(day: str) -> float:
    return mdates.date2num(datetime.fromisoformat(day))


class CompareView(ttk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        self.fonts = app.fonts
        self.scale = app.dpi / 96.0
        self.chart_scale = max(1.0, self.scale)
        self.ids: list[int] = []                 # 고른 순서
        self.slots: dict[int, int] = {}          # player_id -> 색 번호 (빼도 다른 선수의 색은 그대로)
        self.names: dict[int, str] = {}
        self.cache: dict[int, dict] = {}         # player_id -> compare_players 한 항목
        self.inflight: set[int] = set()
        self.shown: list[int] = []               # 지금 차트·표에 보이는 선수 (열 순서)
        self.lines: dict[int, object] = {}       # player_id -> 시장가치 Line2D
        self.summary_cells: dict[tuple[str, int], tk.Label] = {}
        self.marker_images: dict[int, tk.PhotoImage] = {}      # 색 번호 -> 나이별 표 머리 그림
        self.axis = logic.AGE_AXIS
        self.ax = None
        self.hover_points: list[tuple[int, dict, float, float]] = []
        self.hover_marker = self.hover_tip = None
        self.last_motion = 0.0
        s = self.scale
        gap = round(14 * s)

        # --- 선수 고르기: 이름 칸 + 칩 (소개 문구는 2명 미만일 때 빈 화면에 나온다) ----------------
        picker = ttk.Frame(self)
        picker.pack(fill="x")
        self.name = tk.StringVar()
        self.field = SearchField(picker, self.name, placeholder="선수 이름으로 추가", width=22)
        self.field.pack(side="left")
        self.entry = self.field.entry
        self.auto = Autocomplete(
            self.entry, app, min_chars=2, render=logic.suggestion_row, anchor=self.field,
            job=lambda text: (lambda conn: players.suggest_players(conn, text, limit=8)),
            on_accept=self.accept_suggestion)
        self.entry.bind("<Return>", lambda _e: self.app.set_status("이름 목록에서 선수를 고르세요 (↑/↓ 이동, Enter 선택)"),
                        add="+")
        self.chips = ttk.Frame(picker)
        self.chips.pack(side="left", padx=(gap, 0))
        self.count = ttk.Label(picker, text="", style="Muted.TLabel")
        self.count.pack(side="right")
        self.note = ttk.Label(self, text="", style="Muted.TLabel")      # 거절 안내가 있을 때만 보인다

        # --- 본문: 위(차트 | 요약 표), 아래(나이별 표) --------------------------------------
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True, pady=(gap, 0))
        top = ttk.Frame(self.body)
        top.pack(fill="x")
        top.columnconfigure(0, weight=1)
        top.rowconfigure(0, weight=1)

        chart_box = Card(top, padding=(18, 14))
        chart_box.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        bar = chart_box.header("시장가치 비교", pady=4)
        seg = ttk.Frame(bar, style="Surface.TFrame")
        seg.pack(side="right")
        self.axis_buttons = {}
        for value, text in ((logic.AGE_AXIS, "나이 기준"), (logic.DATE_AXIS, "연도 기준")):
            btn = ActionButton(seg, text, command=lambda v=value: self.set_axis(v), kind="SegOff")
            btn.pack(side="left", padx=(round(4 * s), 0))
            self.axis_buttons[value] = btn
        self.style_axis()
        self.figure = Figure(figsize=(6, 3), dpi=100, facecolor=theme.CARD, constrained_layout=True)
        self.canvas = FigureCanvasTkAgg(self.figure, master=chart_box)
        widget = self.canvas.get_tk_widget()
        # career.py 와 같은 이유로 matplotlib 의 배율 보정을 끈다 (Tk 가 이미 물리 픽셀로 보고한다).
        widget.unbind("<Map>")
        self.canvas._set_device_pixel_ratio(1)
        widget.configure(highlightthickness=0, height=round(240 * s), width=round(400 * s), background=theme.CARD)
        widget.pack(fill="both", expand=True)
        self.canvas.mpl_connect("motion_notify_event", self.on_motion)
        self.canvas.mpl_connect("axes_leave_event", lambda _e: self.hide_hover())
        self.canvas.mpl_connect("figure_leave_event", lambda _e: self.hide_hover())

        summary_box = Card(top, padding=(18, 14))
        summary_box.grid(row=0, column=1, sticky="nsew")
        summary_box.header("요약", pady=6)
        self.grid_frame = tk.Frame(summary_box, background=theme.BORDER, borderwidth=0)
        self.grid_frame.pack(fill="x")
        ttk.Label(summary_box, text=logic.COMPARE_EMPHASIS_NOTE, style="CardMuted.TLabel", justify="left",
                  wraplength=round(600 * s)).pack(anchor="w", pady=(round(6 * s), 0))

        bottom = Card(self.body, padding=(18, 14))
        bottom.pack(fill="both", expand=True, pady=(gap, 0))
        title = bottom.header("나이별 리그 출전", pady=6)
        ttk.Label(title, text="칸: 구단 · 리그 출전 시간 · 골+도움 (시즌 시작 7/1 나이). 열을 더블클릭하면 커리어가 열립니다.",
                  style="CardMuted.TLabel").pack(side="left", padx=(round(12 * s), 0))
        columns = (("age", "나이", 64),) + tuple((f"p{i}", "", 240, True) for i in range(logic.COMPARE_MAX))
        self.age_tree = make_tree(bottom, columns, height=8, left=tuple(f"p{i}" for i in range(logic.COMPARE_MAX)),
                                  center=("age",), style="Compare.Treeview", pad=(0, 0))
        self.age_tree.tag_configure("zebra1", background=theme.ZEBRA)
        self.age_tree.bind("<Double-1>", self.on_age_double)

        self.empty_card = Card(self.body, padding=40)
        self.empty = ttk.Label(self.empty_card, text=logic.COMPARE_EMPTY, style="Empty.TLabel", anchor="center",
                               justify="center", wraplength=round(620 * s))
        self.empty.pack(fill="both", expand=True)
        self.refresh()

    def header_text(self):
        return logic.COMPARE_TITLE, logic.COMPARE_SUBTITLE

    # --- 선수 고르기 ---------------------------------------------------------------------
    def accept_suggestion(self, item):
        self.add(item["player_id"], item["name"])
        self.name.set("")

    def add(self, player_id, name=None) -> str:
        """비교 목록에 더한다. 결과('added' | 'duplicate' | 'full')를 상태줄과 탭 안 안내로 알린다."""
        pid = int(player_id)
        if name:
            self.names.setdefault(pid, name)
        self.ids, outcome = logic.compare_add(self.ids, pid)
        if outcome == "added":
            used = set(self.slots.values())
            self.slots[pid] = next(i for i in range(logic.COMPARE_MAX) if i not in used)
        message = logic.compare_message(outcome, self.names.get(pid, f"#{pid}"), len(self.ids))
        self.app.set_status(message)
        self.show_note("" if outcome == "added" else message, error=outcome == "full")
        if outcome == "added":
            self.refresh()
        return outcome

    def remove(self, player_id):
        pid = int(player_id)
        if pid not in self.ids:
            return
        self.ids = [p for p in self.ids if p != pid]
        self.slots.pop(pid, None)
        self.show_note("")
        self.app.set_status(f"{self.names.get(pid, f'#{pid}')}을(를) 비교에서 뺐습니다 ({len(self.ids)}/{logic.COMPARE_MAX}명).")
        self.refresh()

    def color(self, pid) -> str:
        return theme.SERIES[self.slots[pid]]

    def show_note(self, text, *, error=False):
        """'비교에 추가'를 거절한 이유를 탭 안에도 보여 준다. 없으면 줄을 접는다."""
        self.note.configure(text=text, style="Error.TLabel" if error else "Muted.TLabel")
        if text:
            self.note.pack(fill="x", pady=(round(8 * self.scale), 0), before=self.body)
        else:
            self.note.pack_forget()

    # --- 칩 / 화면 갱신 --------------------------------------------------------------------
    def draw_chips(self):
        for child in self.chips.winfo_children():
            child.destroy()
        s = self.scale
        for pid in self.ids:
            slot = self.slots[pid]
            bg, fg = theme.SERIES[slot], theme.SERIES_TEXT[slot]
            chip = ttk.Frame(self.chips, style=f"Series{slot}.TFrame", padding=(round(8 * s), round(2 * s)))
            chip.pack(side="left", padx=(0, round(8 * s)))
            tk.Label(chip, text=f"{theme.SERIES_GLYPHS[slot]} {self.names.get(pid, f'#{pid}')}", background=bg,
                     foreground=fg, font=self.fonts.semibold(10), padx=round(4 * s), pady=round(3 * s)).pack(side="left")
            tk.Button(chip, text="×", command=lambda p=pid: self.remove(p), background=bg, foreground=fg,
                      activebackground=bg, activeforeground=theme.mix(fg, bg, 0.35), relief="flat",
                      borderwidth=0, highlightthickness=0, cursor="hand2", font=self.fonts.semibold(11),
                      padx=round(4 * s), pady=0, takefocus=1).pack(side="left", fill="y")
        self.count.configure(text=f"{len(self.ids)} / {logic.COMPARE_MAX}명")
        self.app.set_compare_count(len(self.ids))

    def chip_names(self) -> list[str]:
        return [chip.winfo_children()[0].cget("text") for chip in self.chips.winfo_children()]

    def refresh(self):
        self.draw_chips()
        missing = [p for p in self.ids if p not in self.cache and p not in self.inflight]
        if missing:
            self.load(missing)
        self.render()

    def load(self, ids):
        self.inflight.update(ids)
        cutoff = self.app.cutoff["game"]

        def done(items):
            self.inflight.difference_update(ids)
            for item in items:
                self.cache[item["player_id"]] = item
                self.names.setdefault(item["player_id"], item["name"])
            unknown = [p for p in ids if p not in self.cache and p in self.ids]
            for pid in unknown:                              # 서비스는 없는 id 를 건너뛴다
                self.ids.remove(pid)
                self.slots.pop(pid, None)
            if unknown:
                self.app.error(ValueError("존재하지 않는 선수는 비교에서 뺐습니다."))
            self.refresh()

        def failed(error):
            self.inflight.difference_update(ids)
            self.app.error(error)

        # 선수당 수 ms 라 진행 문구를 띄우지 않는다: '비교에 추가' 확인 문구가 상태줄에 남아 있게.
        self.app.jobs.submit("선수 비교 불러오기", lambda conn: compare.compare_players(conn, ids, cutoff=cutoff),
                             done, quiet=True, on_error=failed)

    def ready(self) -> bool:
        return len(self.ids) >= logic.COMPARE_MIN and all(p in self.cache for p in self.ids)

    def render(self):
        if len(self.ids) < logic.COMPARE_MIN or not self.ready():
            if len(self.ids) >= logic.COMPARE_MIN:
                text = "비교할 선수 기록을 불러오는 중입니다..."
            else:
                text = logic.COMPARE_ONE_MORE if self.ids else logic.COMPARE_EMPTY
            self.empty.configure(text=text)
            self.empty_card.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.empty_card.lift()
            return
        self.empty_card.place_forget()
        self.shown = list(self.ids)
        items = [self.cache[p] for p in self.shown]
        self.draw_chart(items)
        self.render_summary(items)
        self.render_by_age(items)

    def on_show(self):
        self.render()

    # --- 차트 -----------------------------------------------------------------------------
    def set_axis(self, value):
        self.axis = value
        self.style_axis()
        if self.ready():
            self.draw_chart([self.cache[p] for p in self.shown])

    def style_axis(self):
        for value, btn in self.axis_buttons.items():
            btn.configure(style="SegOn.TButton" if value == self.axis else "SegOff.TButton")

    def draw_chart(self, items):
        s = self.chart_scale
        fig = self.figure
        fig.clear()
        ax = fig.subplots()
        self.ax = ax
        theme.style_axes(ax, s)
        ax.text(0, 1.03, "시장가치 (€M)", transform=ax.transAxes, color=theme.MUTED, fontsize=9 * s,
                ha="left", va="bottom")
        by_age = self.axis == logic.AGE_AXIS
        self.lines = {}
        self.hover_points = []
        top = 0.0
        for item in items:
            pid = item["player_id"]
            slot = self.slots[pid]
            color, marker = theme.SERIES[slot], theme.SERIES_MARKERS[slot]
            series = logic.compare_series(item["valuations"], self.axis)
            if not series["points"]:
                continue
            xs = series["x"] if by_age else [_num(d) for d in series["x"]]
            ys = series["y"]
            line, = ax.plot(xs, ys, color=color, linewidth=1.8 * s, marker=marker, markersize=3.2 * s,
                            label=item["name"], zorder=3)
            self.lines[pid] = line
            k = series["peak"]
            ax.scatter([xs[k]], [ys[k]], s=70 * s, marker=marker, color=color, edgecolor=theme.INK,
                       linewidth=1.0, zorder=5)
            top = max(top, max(ys))
            self.hover_points += [(pid, p, x, y) for p, x, y in zip(series["points"], xs, ys)]
        if not self.lines:
            ax.text(0.5, 0.5, "시장가치 데이터 없음", ha="center", va="center", transform=ax.transAxes,
                    color=theme.MUTED, fontsize=9 * s)
        ax.set_ylim(0, top * 1.12 or 1)
        if by_age:
            ax.xaxis.set_major_locator(MaxNLocator(integer=True, steps=[1, 2, 5]))
            ax.set_xlabel("평가일 나이 (만)", fontsize=9 * s)
        else:
            locator = mdates.AutoDateLocator(minticks=4, maxticks=10)
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
            ax.set_xlabel("평가일", fontsize=9 * s)
        if self.lines:
            ax.legend(loc="upper left", frameon=False, fontsize=8.5 * s, labelcolor=theme.INK, handlelength=1.8,
                      markerscale=1.4)
        self._make_hover(ax, s)
        self.canvas.draw_idle()

    def _make_hover(self, ax, s):
        box = {"boxstyle": "round,pad=0.5", "fc": theme.CARD, "ec": theme.BORDER_STRONG, "lw": 1}
        self.hover_marker, = ax.plot([], [], marker="o", markersize=8 * s, color=theme.PRIMARY,
                                     markeredgecolor=theme.INK, markeredgewidth=0.8, linestyle="none", zorder=7,
                                     visible=False)
        self.hover_tip = ax.annotate("", (0, 0), xytext=(10, 10), textcoords="offset points", fontsize=9 * s,
                                     color=theme.INK, bbox=box, zorder=12, visible=False, annotation_clip=False)
        for artist in (self.hover_marker, self.hover_tip):      # 툴팁이 constrained layout 을 흔들지 않게
            artist.set_in_layout(False)

    def hide_hover(self):
        changed = False
        for artist in (self.hover_marker, self.hover_tip):
            if artist is not None and artist.get_visible():
                artist.set_visible(False)
                changed = True
        if changed:
            self.canvas.draw_idle()

    def on_motion(self, event):
        now = time.monotonic()
        if now - self.last_motion < 1 / 30:          # 대략 30 fps 로 제한 (커리어 화면과 같다)
            return
        self.last_motion = now
        if self.ax is None or event.inaxes is not self.ax or not self.hover_points:
            self.hide_hover()
            return
        index = self.nearest_point(event.x, event.y)
        if index is None:
            self.hide_hover()
            return
        self.show_point(index)

    def nearest_point(self, px, py):
        """화면 픽셀 거리로 가장 가까운 점 (여러 선 중에서). HOVER_RADIUS 보다 멀면 None."""
        coords = self.ax.transData.transform([(x, y) for _pid, _p, x, y in self.hover_points])
        dist = [(cx - px) ** 2 + (cy - py) ** 2 for cx, cy in coords]
        best = min(range(len(dist)), key=dist.__getitem__)
        return best if dist[best] <= (HOVER_RADIUS * self.scale) ** 2 else None

    def show_point(self, index):
        pid, point, x, y = self.hover_points[index]
        ax = self.ax
        self.hover_marker.set_data([x], [y])
        self.hover_marker.set_markerfacecolor(self.color(pid))
        tip = self.hover_tip
        tip.set_text("\n".join(logic.compare_tooltip(self.cache[pid]["name"], point)))
        tip.xy = (x, y)
        lo, hi = ax.get_xlim()
        left = hi != lo and (x - lo) / (hi - lo) > 0.65
        below = y > ax.get_ylim()[1] * 0.55
        tip.set_position((-12 if left else 12, -12 if below else 12))
        tip.set_ha("right" if left else "left")
        tip.set_va("top" if below else "bottom")
        self.hover_marker.set_visible(True)
        tip.set_visible(True)
        self.canvas.draw_idle()

    # --- 요약 표 ---------------------------------------------------------------------------
    def render_summary(self, items):
        grid = self.grid_frame
        for child in grid.winfo_children():
            child.destroy()
        self.summary_cells = {}
        s = self.scale
        n = len(items)
        grid.columnconfigure(0, weight=0, minsize=round(150 * s))
        for j in range(1, logic.COMPARE_MAX + 1):
            grid.columnconfigure(j, weight=1 if j <= n else 0, uniform="player" if j <= n else "",
                                 minsize=round(104 * s) if j <= n else 0)
        body, label_font = self.fonts.spec("body"), self.fonts.spec("label")
        tk.Frame(grid, background=theme.CARD).grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=(1, 0))
        for j, item in enumerate(items):
            pid = item["player_id"]
            slot = self.slots[pid]
            cell = tk.Frame(grid, background=theme.CARD)
            cell.grid(row=0, column=j + 1, sticky="nsew", padx=(1, 1 if j == n - 1 else 0), pady=(1, 0))
            tk.Frame(cell, background=theme.SERIES[slot], height=round(4 * s)).pack(fill="x")
            line = tk.Frame(cell, background=theme.CARD)
            line.pack(pady=(round(3 * s), 0))
            glyph = tk.Label(line, text=theme.SERIES_GLYPHS[slot], background=theme.CARD,
                             foreground=theme.SERIES[slot], font=self.fonts.semibold(10))
            glyph.pack(side="left")
            name = tk.Label(line, text=item["name"], background=theme.CARD, foreground=theme.INK,
                            font=self.fonts.semibold(10), wraplength=round(120 * s), justify="center")
            name.pack(side="left", padx=(round(3 * s), 0))
            ttk.Button(cell, text="커리어 보기", style="Link.TButton", takefocus=1,
                       command=lambda p=pid: self.open_career(p)).pack(pady=(0, round(3 * s)))
            for widget in (cell, line, glyph, name):
                widget.bind("<Double-1>", lambda _e, p=pid: self.open_career(p))
        for i, row in enumerate(logic.compare_table(items), start=1):
            bg = theme.CARD if i % 2 else theme.ZEBRA
            last = i == len(logic.COMPARE_ROWS)
            tk.Label(grid, text=row["label"], background=bg, foreground=theme.MUTED, font=label_font, anchor="w",
                     padx=round(8 * s), pady=round(1 * s)).grid(row=i, column=0, sticky="nsew", padx=(1, 0),
                                                                 pady=(0, 1 if last else 0))
            for j, text in enumerate(row["cells"]):
                best = j in row["best"]
                cell = tk.Label(grid, text=text, background=theme.BEST_TINT if best else bg,
                                foreground=theme.PRIMARY if best else theme.INK,
                                font=self.fonts.semibold(10) if best else body, anchor="center",
                                padx=round(6 * s), pady=round(1 * s))
                cell.grid(row=i, column=j + 1, sticky="nsew", padx=(1, 1 if j == n - 1 else 0),
                          pady=(0, 1 if last else 0))
                cell.bind("<Double-1>", lambda _e, p=items[j]["player_id"]: self.open_career(p))
                self.summary_cells[(row["key"], j)] = cell

    def summary_players(self) -> list[int]:
        """요약 표의 선수 열 (열 순서)."""
        return list(self.shown) if self.summary_cells else []

    # --- 나이별 표 -------------------------------------------------------------------------
    def _marker_image(self, slot) -> tk.PhotoImage:
        """나이별 표 열 머리의 시리즈 표시: 차트와 같은 색·모양(●■▲◆)을 머리 바탕(HOVER) 위에 그린 작은 그림."""
        if slot in self.marker_images:
            return self.marker_images[slot]
        size = max(9, round(11 * self.scale))
        image = tk.PhotoImage(master=self, width=size, height=size)
        image.put(theme.HOVER, to=(0, 0, size, size))
        c, r = (size - 1) / 2, size / 2
        shape = theme.SERIES_MARKERS[slot]
        for y in range(size):
            for x in range(size):
                dx, dy = x - c, y - c
                inside = {"o": dx * dx + dy * dy <= r * r,
                          "s": abs(dx) <= r * 0.82 and abs(dy) <= r * 0.82,
                          "^": y >= 1 and abs(dx) <= (y + 0.5) / 2,
                          "D": abs(dx) + abs(dy) <= r}[shape]
                if inside:
                    image.put(theme.SERIES[slot], to=(x, y, x + 1, y + 1))
        self.marker_images[slot] = image
        return image

    def render_by_age(self, items):
        tree = self.age_tree
        clear_tree(tree)
        keys = [f"p{j}" for j in range(len(items))]
        tree.configure(displaycolumns=("age", *keys))
        for j, item in enumerate(items):
            slot = self.slots[item["player_id"]]
            tree.heading(f"p{j}", text=f"  {item['name']}", image=self._marker_image(slot), anchor="w")
        for i, (age, cells) in enumerate(logic.by_age_table(items)):
            tree.insert("", "end", values=(f"{age}세", *cells), tags=(f"zebra{i % 2}",))

    def on_age_double(self, event):
        column = self.age_tree.identify_column(event.x)            # '#1' = 나이, '#2' 부터 선수
        index = int(column[1:]) - 2 if column.startswith("#") and column[1:].isdigit() else -1
        if 0 <= index < len(self.shown):
            self.open_career(self.shown[index])
            return "break"
        return None

    def open_career(self, pid):
        self.hide_hover()
        self.app.open_career(pid, origin="compare")
