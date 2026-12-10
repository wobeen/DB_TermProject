"""선수 검색 화면: 큰 검색 칸 + 필터 칩, '선수 목록 N명' 카드, 선택한 선수의 프로필 카드, 주요 포지션·시즌 기록.

필터 칩(리그·포지션·국적·나이)을 누르면 그 조건을 고르는 패널이 칩 줄 아래에 펼쳐진다 (같은 칩을 다시 누르면 접힌다).
GUI 에는 SQL 이 없다. 검색·프로필 자료는 scouting.services.players 가 작업 스레드의 연결에서 돌려준다.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from scouting.services import players
from .. import logic, theme
from ..common import clear_tree, make_tree
from ..components import (ActionButton, Card, CheckChip, Chip, Flow, MiniPitch, PrimaryButton, SearchField,
                          divider, scale_of)
from ..widgets import Autocomplete, PitchPicker
from .charts import SeasonBarsChart
from .detail import DetailPanel

PAGE_SIZE = 20
DETAIL_DELAY_MS = 120          # 방향키로 행을 훑을 때 프로필을 매번 읽지 않게
COMPACT_TABLE_WIDTH = 760      # 논리 px: 선수 목록 표가 이보다 좁으면 국적·최고 가치 열을 접는다
PANEL_TITLES = {"league": "리그 · 구단", "position": "포지션", "nat": "국적", "age": "나이"}
RESULTS_MIN_HEIGHT = 240       # 논리 px: 선수 목록 카드가 이보다 낮아지면 아래 두 카드를 접는다


class InlineError(ValueError):
    """입력 칸 아래에 직접 안내를 띄운 오류: 대화상자 없이 검색만 막는다."""


class SearchView(ttk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        s = self.scale = scale_of(parent)
        self.page = 0
        self.total = 0
        self.last_filters: dict | None = None
        self.pending = False
        self.rows: dict[int, dict] = {}            # 보이는 행의 검색 결과 (관심 선수에 담을 값)
        self.detail_after = None
        self.detail_wanted: int | None = None
        self.open_panel: str | None = None
        self._fit_after = None
        gap = round(16 * s)

        self.name = tk.StringVar()
        self.formation = tk.StringVar(value=logic.NO_FORMATION)
        self.nat = tk.StringVar()
        self.club = tk.StringVar()
        self.min_age = tk.StringVar()
        self.max_age = tk.StringVar()
        self.u23 = tk.BooleanVar(value=False)
        self.entries = []

        self.columnconfigure(0, weight=62, uniform="cols")
        self.columnconfigure(1, weight=38, uniform="cols")
        self.rowconfigure(3, weight=1)

        # --- 검색 줄: 이름(선수·구단 연관검색어) + 검색 단추 --------------------------------------
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, sticky="ew")
        self.field = SearchField(bar, self.name, placeholder=logic.SEARCH_PLACEHOLDER, font=(app.fonts.ko, 12),
                                 pady=9)
        self.field.pack(side="left", fill="x", expand=True)
        self.name_entry = self.field.entry
        self.name_auto = Autocomplete(
            self.name_entry, app, min_chars=2, render=logic.suggestion_row, anchor=self.field,
            job=lambda text: (lambda conn: players.suggest_players(conn, text, limit=8)),
            on_accept=self.accept_player)
        self.entries.append(self.name_entry)
        self.search_btn = PrimaryButton(bar, "검색", command=lambda: self.search(0), on=theme.PAGE,
                                        padding=(round(24 * s), round(10 * s)))
        self.search_btn.pack(side="left", fill="y", padx=(round(12 * s), 0))
        # '필터' 토글: 칩 줄과 열린 패널을 통째로 접고 편다 (처음에는 접혀 있다)
        self.filter_btn = Chip(bar, "필터", command=self.toggle_filters, padding=(round(12 * s), round(10 * s)))
        self.filter_btn.pack(side="left", fill="y", padx=(round(10 * s), 0))

        # --- 필터 칩 줄 (좁으면 다음 줄로 넘어간다) ------------------------------------------------
        self.chip_row = Flow(self, gap=10, row_gap=8)
        self.chips = {}
        for key in ("league", "position", "nat", "age"):
            self.chips[key] = self.chip_row.add(Chip(self.chip_row, "", command=lambda k=key: self.toggle_panel(k)))
        self.u23_chip = self.chip_row.add(CheckChip(self.chip_row, f"{logic.U23_AGE}세 이하", self.u23,
                                                    command=self.on_u23))
        self.chip_row.add(divider(self.chip_row, height=22), gap=16)
        self.reset_btn = self.chip_row.add(ActionButton(self.chip_row, "필터 초기화", command=self.reset, kind="Link",
                                                        on=theme.PAGE, icon_name="refresh", icon_size=16), gap=16)
        # 접힌 상태에서 걸린 조건이 있으면 한 줄 요약
        self.summary = ttk.Frame(self)
        self.summary_label = ttk.Label(self.summary, text="", style="Summary.TLabel", cursor="hand2")
        self.summary_label.pack(side="left")
        self.summary_label.bind("<Button-1>", lambda _e: self.set_filters_open(True))
        self.summary_reset = ActionButton(self.summary, "✕ 초기화", command=self.reset, kind="Link", on=theme.PAGE)
        self.summary_reset.pack(side="left", padx=(round(10 * s), 0))
        self.filters_open = False

        # --- 필터 패널 (칩을 누르면 펼쳐진다): 머리 줄에 제목과 '접기', 아래에 입력 칸 ---------------------
        self.panel = Card(self, padding=(18, 12))
        panel_head = ttk.Frame(self.panel, style="Surface.TFrame")
        panel_head.pack(fill="x", pady=(0, round(8 * s)))
        self.panel_title = ttk.Label(panel_head, text="", style="CardStrong.TLabel")
        self.panel_title.pack(side="left")
        self.panel_close = ActionButton(panel_head, "접기", command=lambda: self.toggle_panel(None), kind="Ghost",
                                        icon_name="chevron_up", icon_size=14)
        self.panel_close.pack(side="right")
        self.panel_frames = {key: ttk.Frame(self.panel, style="Surface.TFrame") for key in self.chips}
        self._build_league(self.panel_frames["league"])
        self._build_position(self.panel_frames["position"])
        self._build_nationality(self.panel_frames["nat"])
        self._build_age(self.panel_frames["age"])
        for widget in self.entries:      # 연관검색어 Enter 처리 뒤에 일반 검색이 이어지도록 add="+"
            widget.bind("<Return>", lambda _e: self.search(0), add="+")
        for var in (self.nat, self.min_age, self.max_age):
            var.trace_add("write", lambda *_: self.refresh_chips())
        self.max_age.trace_add("write", lambda *_: self.u23.set(self.max_age.get().strip() == str(logic.U23_AGE)))

        # --- 선수 목록 카드 -------------------------------------------------------------------
        results = Card(self, padding=(18, 16))
        results.grid(row=3, column=0, sticky="nsew", pady=(gap, 0))
        head = results.header("선수 목록")
        self.count = results.count_label
        self.next = ActionButton(head, command=lambda: self.search(self.page + 1, use_last=True), kind="Ghost",
                                 icon_name="chevron_right", icon_size=16, state="disabled")
        self.next.pack(side="right")
        self.pager = ttk.Label(head, text="", style="CardMuted.TLabel")
        self.pager.pack(side="right", padx=round(4 * s))
        self.prev = ActionButton(head, command=lambda: self.search(self.page - 1, use_last=True), kind="Ghost",
                                 icon_name="chevron_left", icon_size=16, state="disabled")
        self.prev.pack(side="right")
        self.forward_btn = ActionButton(head, "방금 본 커리어", command=lambda: app.show_career(), kind="Link")
        self.forward_btn.pack(side="right", padx=(0, round(12 * s)))
        columns = (
            ("name", "선수", 170, True), ("pos", "포지션", 88), ("nat", "국적", 100, True),
            ("age", "나이", 44), ("club", "소속", 140, True), ("tenure", "재직 기간", 290),
            ("value", "시장가치", 72), ("peak", "최고 가치", 76), ("star", "관심", 42),
        )
        self.tree = make_tree(results, columns, height=8, left=("name", "pos", "nat", "club", "tenure"),
                              center=("age", "star"), style="Players.Treeview", pad=(0, 0))
        self.all_columns = ("name", "pos", "club", "tenure", "nat", "age", "value", "peak", "star")
        for col in ("name", "club"):         # 재직 기간 열이 붙어도 이름·소속이 읽히게
            self.tree.column(col, minwidth=round(96 * s))
        self.base_widths = {c[0]: round(c[2] * s) for c in columns}
        self.tenure_visible = self.compact = False
        self.show_tenure(False)
        self.tree.bind("<Configure>", self.on_tree_resize, add="+")
        self.tree.tag_configure("zebra1", background=theme.ZEBRA)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.on_select())
        self.tree.bind("<Double-1>", lambda _e: self.open_selected())
        self.tree.bind("<Return>", lambda _e: self.open_selected())
        self.tree.bind("<Button-1>", self.on_click, add="+")
        self.menu = tk.Menu(self.tree, tearoff=0, font=app.fonts.spec("body"), background=theme.CARD,
                            foreground=theme.INK, activebackground=theme.PRIMARY_FILL, activeforeground=theme.INK)
        self.menu.add_command(label="커리어 보기", command=self.open_selected)
        self.menu.add_command(label="비교에 추가", command=self.add_selected_to_compare)
        self.menu.add_command(label="관심 선수 추가/해제", command=self.toggle_selected_favourite)
        self.tree.bind("<Button-3>", self.on_context_menu)
        self.empty = ttk.Label(self.tree, text=logic.DESCRIPTION, style="Empty.TLabel", wraplength=round(420 * s),
                               justify="center")
        self.empty.place(relx=0.5, rely=0.4, anchor="center")

        # --- 아래: 주요 포지션 / 시즌 기록 ---------------------------------------------------------
        self.lower = lower = ttk.Frame(self)
        lower.grid(row=4, column=0, sticky="nsew", pady=(gap, 0))
        lower.columnconfigure(0, weight=4, uniform="lower")
        lower.columnconfigure(1, weight=6, uniform="lower")
        pitch_card = Card(lower, padding=(18, 14))
        pitch_card.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        pitch_card.header("주요 포지션", pady=6)
        self.pitch_note = ttk.Label(pitch_card, text="", style="CardMuted.TLabel", anchor="center")
        self.pitch_note.pack(side="bottom", fill="x", pady=(round(4 * s), 0))     # 좁아도 제목 줄을 밀어내지 않게 아래에
        self.pitch = MiniPitch(pitch_card, font=(app.fonts.num, 10, "bold"), height=140)
        self.pitch.pack(fill="both", expand=True)
        bars_card = Card(lower, padding=(18, 14))
        bars_card.grid(row=0, column=1, sticky="nsew")
        bars_head = bars_card.header("시즌 기록", pady=2)
        for text, color in (("도움", theme.SECONDARY), ("득점", theme.PRIMARY)):
            ttk.Label(bars_head, text=text, style="CardMuted.TLabel").pack(side="right", padx=(0, round(10 * s)))
            ttk.Label(bars_head, text="■", style="Card.TLabel", foreground=color).pack(side="right",
                                                                                      padx=(0, round(4 * s)))
        self.bars = SeasonBarsChart(bars_card, app, height=round(150 * s))
        self.bars.widget.pack(fill="both", expand=True)

        # --- 오른쪽: 프로필 카드 ----------------------------------------------------------------
        self.detail = DetailPanel(self, app, on_career=self.open_selected, on_compare=self.add_selected_to_compare)
        self.detail.grid(row=2, column=1, rowspan=3, sticky="nsew", padx=(gap, 0), pady=(gap, 0))
        self.compare_btn = self.detail.compare_btn
        self.career_btn = self.detail.career_btn
        app.favourite_listeners.append(self.refresh_stars)
        self.refresh_chips()
        self.set_filters_open(False)        # 걸린 조건이 없으면 필터는 접힌 채로 시작한다
        self.bind("<Configure>", lambda _e: self._schedule_fit(), add="+")

    # --- 높이 맞추기: 창이 낮으면 아래 두 카드를 접어 선수 목록이 사라지지 않게 한다 --------------------------
    def _schedule_fit(self):
        if self._fit_after is None:
            self._fit_after = self.after_idle(self.fit_rows)

    def fit_rows(self):
        self._fit_after = None
        s = self.scale
        rows = [self.name_entry.master.master]                   # 검색 줄
        if self.filters_open:
            rows.append(self.chip_row)
        elif self.summary_label.cget("text"):
            rows.append(self.summary)
        if self.open_panel:
            rows.append(self.panel)
        need = sum(w.winfo_reqheight() + round(12 * s) for w in rows)
        need += round(RESULTS_MIN_HEIGHT * s) + self.lower.winfo_reqheight() + round(32 * s)
        show = self.winfo_height() >= need
        if show != bool(self.lower.winfo_manager()):
            if show:
                self.lower.grid()
            else:
                self.lower.grid_remove()

    # --- 필터 패널 ---------------------------------------------------------------------------
    def _field(self, flow, text, widget_factory):
        """패널의 '라벨 + 입력' 한 묶음. Flow 가 너비에 맞춰 줄을 바꾼다."""
        group = ttk.Frame(flow, style="Surface.TFrame")
        ttk.Label(group, text=text, style="CardMuted.TLabel").pack(anchor="w", pady=(0, round(4 * self.scale)))
        widget = widget_factory(group)
        widget.pack(anchor="w")
        flow.add(group, gap=18)
        return widget

    def _build_league(self, frame):
        """거쳐 간 구단: 리그를 고른 뒤 구단을 고르거나, 구단 이름으로 찾는다. 직접 고른 구단이 이름 검색보다 우선한다."""
        s = self.scale
        flow = Flow(frame, gap=18, row_gap=10, style="Surface.TFrame")
        flow.pack(fill="x")
        self.league = tk.StringVar(value=logic.LEAGUE_ALL)
        self.league_items = logic.league_options(self.app.leagues)
        self.league_box = self._field(flow, "리그 (거쳐 간 구단)", lambda p: ttk.Combobox(
            p, textvariable=self.league, state="readonly", width=30, values=[label_ for label_, _ in self.league_items]))
        self.league_box.bind("<<ComboboxSelected>>", lambda _e: self.on_league())
        self.club_cache: dict[str, list[dict]] = {}
        self.club_items: list[tuple[str, int | None]] = [(logic.CLUB_ALL, None)]
        self.club_pick = tk.StringVar(value=logic.CLUB_ALL)
        self.club_box = self._field(flow, "구단", lambda p: ttk.Combobox(
            p, textvariable=self.club_pick, state="disabled", width=24, values=[logic.CLUB_ALL]))
        self.club_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_club_note())
        self.club_field = self._field(flow, "구단 이름으로 찾기", lambda p: SearchField(
            p, self.club, placeholder="예: Liverpool", on=theme.CARD, width=16, pady=4))
        self.club_entry = self.club_field.entry
        self.club_auto = Autocomplete(
            self.club_entry, self.app, min_chars=2, render=lambda item: item["name"], anchor=self.club_field,
            job=lambda text: (lambda conn: players.suggest_clubs(conn, text, limit=8)),
            on_accept=lambda item: self.club.set(item["name"]))
        self.entries.append(self.club_entry)
        self.club_note = ttk.Label(frame, text="", style="CardMuted.TLabel")
        self.club_note.pack(anchor="w", pady=(round(10 * s), 0))
        self.club.trace_add("write", lambda *_: self.refresh_club_note())
        self.refresh_club_note()

    def _build_position(self, frame):
        """포메이션 -> 자리 고르기 (선수 등록 주 포지션 기준)."""
        s = self.scale
        flow = Flow(frame, gap=24, row_gap=12, style="Surface.TFrame")
        flow.pack(fill="x")
        side = ttk.Frame(flow, style="Surface.TFrame")
        ttk.Label(side, text="포메이션", style="CardMuted.TLabel").pack(anchor="w", pady=(0, round(4 * s)))
        self.formation_box = ttk.Combobox(side, textvariable=self.formation, state="readonly", width=14,
                                          values=(logic.NO_FORMATION, *logic.FORMATIONS))
        self.formation_box.pack(anchor="w")
        self.formation_box.bind("<<ComboboxSelected>>", lambda _e: self.on_formation())
        self.picked_label = ttk.Label(side, text="", style="CardStrong.TLabel")
        self.picked_label.pack(anchor="w", pady=(round(14 * s), round(6 * s)))
        self.clear_btn = ActionButton(side, "지우기", command=lambda: self.picker.clear())
        self.clear_btn.pack(anchor="w")
        ttk.Label(side, text="선수 등록 주 포지션 기준.\n점을 눌러 여러 자리를 고릅니다.", style="CardMuted.TLabel",
                  justify="left").pack(anchor="w", pady=(round(14 * s), 0))
        flow.add(side)
        self.picker = flow.add(PitchPicker(flow, self.app, on_change=self.refresh_picked, width=230))
        self.refresh_picked()

    def _build_nationality(self, frame):
        """국적: 목록에서만 고른다 (한글 별칭도 찾는다)."""
        s = self.scale
        ttk.Label(frame, text="국적 (영문 또는 한글, 목록에서 고르기)", style="CardMuted.TLabel").pack(
            anchor="w", pady=(0, round(4 * s)))
        self.nat_field = SearchField(frame, self.nat, placeholder="예: 한국, Spain", on=theme.CARD, width=28, pady=4)
        self.nat_field.pack(anchor="w")
        self.nat_entry = self.nat_field.entry
        self.nat_error = ttk.Label(frame, text=logic.NATIONALITY_ERROR, style="CardError.TLabel")
        self.nat_auto = Autocomplete(
            self.nat_entry, self.app, min_chars=1, render=str, anchor=self.nat_field,
            local=lambda text: logic.suggest_nationalities(text, self.app.nationalities),
            on_accept=self.accept_nationality)
        self.nat.trace_add("write", lambda *_: self.nat_error.pack_forget())
        self.entries.append(self.nat_entry)

    def _build_age(self, frame):
        s = self.scale
        ttk.Label(frame, text="나이 범위 (기준일 만 나이)", style="CardMuted.TLabel").pack(anchor="w",
                                                                                 pady=(0, round(4 * s)))
        ages = ttk.Frame(frame, style="Surface.TFrame")
        ages.pack(anchor="w")
        low = ttk.Entry(ages, textvariable=self.min_age, width=5)
        low.pack(side="left")
        ttk.Label(ages, text="세부터", style="Card.TLabel").pack(side="left", padx=round(6 * s))
        high = ttk.Entry(ages, textvariable=self.max_age, width=5)
        high.pack(side="left")
        ttk.Label(ages, text="세까지", style="Card.TLabel").pack(side="left", padx=round(6 * s))
        ttk.Label(frame, text=f"'{logic.U23_AGE}세 이하' 칩은 최대 나이를 {logic.U23_AGE}로 맞춥니다.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(round(8 * s), 0))
        self.entries += [low, high]

    def toggle_panel(self, key):
        """같은 칩을 다시 누르거나 key=None 이면 접는다."""
        self.set_panel(None if key == self.open_panel else key)

    def set_panel(self, key):
        if key and not self.filters_open:
            self.set_filters_open(True)
        for name, frame in self.panel_frames.items():
            if name == key:
                frame.pack(fill="x")
            else:
                frame.pack_forget()
        self.open_panel = key
        if key:
            self.panel_title.configure(text=PANEL_TITLES[key])
            self.panel.grid(row=2, column=0, sticky="ew", pady=(round(12 * self.scale), 0))
        else:
            self.panel.grid_remove()
        self.refresh_chips()

    def toggle_filters(self):
        self.set_filters_open(not self.filters_open)

    def set_filters_open(self, flag: bool):
        """필터 칩 줄과 열린 패널을 펴거나 접는다. 접으면 걸린 조건만 한 줄 요약으로 남긴다."""
        self.filters_open = flag
        self.filter_btn.set_selected(flag)
        if flag:
            self.chip_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(round(12 * self.scale), 0))
        else:
            self.chip_row.grid_remove()
            if self.open_panel:
                self.set_panel(None)
        self.refresh_summary()

    def active_filters(self) -> list[str]:
        """지금 걸린 조건의 칩 글 (요약 줄용)."""
        mode, _ids, text = self.club_filter()
        codes = self.picker.codes()
        parts = []
        if mode is not None:
            parts.append(logic.league_chip_text(mode, league=self.league.get(), club=self.club_pick.get(),
                                                text=text or ""))
        if codes:
            parts.append(logic.position_chip_text(codes))
        if self.nat.get().strip():
            parts.append(logic.nationality_chip_text(self.nat.get()))
        if logic.age_filter_active(self.min_age.get(), self.max_age.get()):
            parts.append(logic.age_chip_text(self.min_age.get(), self.max_age.get()))
        if self.max_age.get().strip() == str(logic.U23_AGE) and not self.min_age.get().strip():
            parts.append(f"{logic.U23_AGE}세 이하")       # '23세 이하' 칩 (최소 나이가 있으면 위의 범위 글에 들어 있다)
        return parts

    def refresh_summary(self):
        text = "" if self.filters_open else logic.filter_summary(self.active_filters())
        self.summary_label.configure(text=text)
        if text:
            self.summary.grid(row=1, column=0, columnspan=2, sticky="w", pady=(round(12 * self.scale), 0))
        else:
            self.summary.grid_remove()
        self._schedule_fit()

    def refresh_chips(self):
        if not hasattr(self, "picker"):
            return
        mode, _ids, text = self.club_filter()
        codes = self.picker.codes()
        texts = {
            "league": logic.league_chip_text(mode, league=self.league.get(), club=self.club_pick.get(),
                                             text=text or ""),
            "position": logic.position_chip_text(codes),
            "nat": logic.nationality_chip_text(self.nat.get()),
            "age": logic.age_chip_text(self.min_age.get(), self.max_age.get()),
        }
        active = {"league": mode is not None, "position": bool(codes), "nat": bool(self.nat.get().strip()),
                  "age": logic.age_filter_active(self.min_age.get(), self.max_age.get())}
        for key, chip in self.chips.items():
            chip.configure(text=texts[key])
            chip.set_selected(active[key] or self.open_panel == key)
        if hasattr(self, "summary"):
            self.refresh_summary()

    def on_u23(self):
        if self.u23.get():
            self.max_age.set(str(logic.U23_AGE))
        elif self.max_age.get().strip() == str(logic.U23_AGE):
            self.max_age.set("")

    # --- 연관검색어 / 포메이션 --------------------------------------------------------
    def accept_player(self, item):
        self.name.set(item["name"])
        self.app.open_career(item["player_id"])

    def accept_nationality(self, country):
        self.nat.set(country)
        self.nat_error.pack_forget()

    def on_formation(self):
        self.picker.set_formation(self.formation.get())

    def set_formation(self, name):
        self.formation.set(name or logic.NO_FORMATION)
        self.on_formation()

    def refresh_picked(self):
        codes = self.picker.codes()
        self.picked_label.configure(text="선택한 포지션: " + (", ".join(codes) if codes else "없음"))
        self.clear_btn.state(["!disabled"] if codes else ["disabled"])
        self.refresh_chips()

    def show_tenure(self, visible: bool):
        """구단 조건이 있으면 '재직 기간'을 소속 바로 뒤에 보이고, 자리를 내주려고 국적·최고 가치 열은 접는다."""
        self.tenure_visible = visible
        self.layout_columns(force=True)

    def on_tree_resize(self, event):
        """표가 좁으면(작은 노트북 화면) 국적·최고 가치 열을 접는다. 둘 다 오른쪽 프로필 카드에서 보인다."""
        compact = event.width < COMPACT_TABLE_WIDTH * self.scale
        if compact != self.compact:
            self.compact = compact
            self.layout_columns()

    def layout_columns(self, *, force: bool = False):
        hidden = {"nat", "peak"} if (self.tenure_visible or self.compact) else set()
        if not self.tenure_visible:
            hidden.add("tenure")
        cols = tuple(c for c in self.all_columns if c not in hidden)
        if not force and tuple(self.tree.cget("displaycolumns")) == cols:
            return
        self.tree.configure(displaycolumns=cols)
        for col in cols:        # 열을 보이거나 숨길 때 늘어난 너비를 처음 값으로 되돌려 남는 폭만 늘어나는 열에 나눠 준다
            self.tree.column(col, width=self.base_widths[col])

    def league_id(self):
        return dict(self.league_items).get(self.league.get())

    def league_clubs(self, league_id):
        if league_id not in self.club_cache:
            self.club_cache[league_id] = players.league_clubs(self.app.conn, league_id)    # 1~2 ms, 리그별로 한 번만
        return self.club_cache[league_id]

    def on_league(self):
        league_id = self.league_id()
        self.club_pick.set(logic.CLUB_ALL)
        if league_id is None:
            self.club_items = [(logic.CLUB_ALL, None)]
            self.club_box.configure(state="disabled", values=[logic.CLUB_ALL])
        else:
            self.club_items = logic.club_options(self.league_clubs(league_id))
            self.club_box.configure(state="readonly", values=[label_ for label_, _ in self.club_items])
        self.refresh_club_note()

    def club_filter(self):
        """(적용 방식, 구단 id 목록|None, 이름 일부): 직접 고른 구단 > 이름 일부 > 리그 전체."""
        league_id = self.league_id()
        league_ids = [c["club_id"] for c in self.league_clubs(league_id)] if league_id else None
        picked = dict(self.club_items).get(self.club_pick.get()) if league_id else None
        mode, ids = logic.club_filter(picked, league_ids, self.club.get())
        return mode, ids, (self.club.get().strip() or None)

    def refresh_club_note(self):
        mode, _ids, text = self.club_filter()
        self.club_note.configure(text=logic.club_filter_note(
            mode, club=self.club_pick.get(), league=self.league.get(), text=text or ""))
        self.refresh_chips()

    def refresh_nav(self):
        self.forward_btn.state(["!disabled"] if self.app.career.player_id else ["disabled"])

    def header_text(self):
        return logic.SEARCH_TITLE, logic.SEARCH_SUBTITLE

    def reset(self):
        for var in (self.name, self.nat, self.club, self.min_age, self.max_age):
            var.set("")
        self.league.set(logic.LEAGUE_ALL)
        self.on_league()
        self.set_formation("")
        self.nat_error.pack_forget()

    def filters(self):
        nat = None
        if self.nat.get().strip():
            nat = logic.resolve_nationality(self.nat.get(), self.app.nationalities)
            if nat is None:
                self.set_panel("nat")
                self.nat_error.pack(anchor="w", pady=(round(6 * self.scale), 0), after=self.nat_field)
                raise InlineError(logic.NATIONALITY_ERROR)
            self.nat.set(nat)             # 한글 별칭으로 쓴 경우 정식 이름으로 바꿔 보여 준다
        lo = logic.parse_int(self.min_age.get(), "최소 나이", 1, 100)
        hi = logic.parse_int(self.max_age.get(), "최대 나이", 1, 100)
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("나이: 최소가 최대보다 클 수 없습니다.")
        mode, club_ids, club_text = self.club_filter()
        return {
            "name": self.name.get().strip() or None,
            "nationality": nat,
            "club_mode": mode,
            "club_ids": club_ids,
            "club_text": club_text if mode == "text" else None,
            "min_age": lo,
            "max_age": hi,
            "sub_positions": logic.sub_positions_for(self.picker.codes()) or None,
        }

    def search(self, page=0, *, use_last=False, open_index=None):
        """use_last: 페이지 이동처럼 마지막으로 검색한 조건을 그대로 쓴다. open_index: 로드 후 그 위치의 선수를 연다."""
        for auto in (self.name_auto, self.nat_auto, self.club_auto):
            auto.close()
        try:
            filters = self.last_filters if (use_last and self.last_filters is not None) else self.filters()
        except InlineError as exc:
            self.app.set_status(str(exc))
            return
        except ValueError as exc:
            self.app.error(exc)
            return
        page = max(0, page)
        self.pending = True

        def job(connection):
            kw = {k: v for k, v in filters.items() if k not in ("club_mode", "club_ids", "club_text")}
            ids = filters["club_ids"]
            if ids is None and filters["club_text"]:
                ids = players.club_ids_by_name(connection, filters["club_text"])    # 한 번에 풀어 id 로 거른다
                if not ids:
                    return 0, [], {}, None
            total = players.count_players_ext(connection, club_ids=ids, **kw)
            rows = players.search_players_ext(connection, club_ids=ids, **kw, limit=PAGE_SIZE,
                                              offset=page * PAGE_SIZE)
            tenures = players.club_tenures(connection, [r["player_id"] for r in rows], ids) if ids else {}
            return total, rows, tenures, ids

        def done(data):
            self.total, rows, tenures, club_ids = data
            self.show_tenure(bool(club_ids))
            self.page = page
            self.last_filters = filters
            self.pending = False
            if not use_last:                    # 새 검색이면 열려 있던 커리어는 더 이상 이 목록의 일부가 아니다
                self.app.career.index = None
            clear_tree(self.tree)
            self.rows = {row["player_id"]: row for row in rows}
            for i, row in enumerate(rows):
                pid = row["player_id"]
                self.tree.insert("", "end", iid=str(pid), tags=(f"zebra{i % 2}",), values=(
                    row["name"], logic.position_label(row["pos_group"], row["sub_position"]),
                    row["country_of_citizenship"] or "-",
                    "-" if row["age"] is None else str(row["age"]),
                    row["current_club_name"] or "-", logic.stint_text(tenures.get(pid, [])),
                    logic.eur(row["latest_value_eur"]) + "  ",
                    logic.eur(row["peak_value_eur"]) + "  ",
                    logic.STAR_ON if self.app.is_favourite(pid) else logic.STAR_OFF,
                ))
            pages = max(1, -(-self.total // PAGE_SIZE))
            self.count.configure(text=f"{self.total:,}명")
            self.pager.configure(text=f"{page + 1} / {pages} 쪽")
            self.prev.state(["!disabled"] if page else ["disabled"])
            self.next.state(["!disabled"] if (page + 1) * PAGE_SIZE < self.total else ["disabled"])
            children = self.tree.get_children()
            if children:
                self.empty.place_forget()
                self.select_row(0)
            else:
                self.empty.configure(text=logic.EMPTY_SEARCH)
                self.empty.place(relx=0.5, rely=0.4, anchor="center")
            if open_index is not None and children:
                self.open_index(open_index)

        self.app.jobs.submit(
            "선수 검색", job, done, button=self.search_btn, busy="선수를 찾는 중",
            done=lambda result, t: f"선수 {result[0]:,}명을 찾았습니다 ({t:.1f}초)",
            on_error=lambda _e: setattr(self, "pending", False))

    # --- 선택 / 프로필 ------------------------------------------------------------------
    def on_select(self):
        pid = self.selected_pid()
        if pid is None or pid == self.detail_wanted:
            return
        self.detail_wanted = pid
        if self.detail_after is not None:
            self.after_cancel(self.detail_after)
        self.detail_after = self.after(DETAIL_DELAY_MS, lambda: self.load_detail(pid))

    def load_detail(self, pid):
        self.detail_after = None
        if pid != self.detail_wanted:
            return

        def job(connection):
            return (players.player_card(connection, pid), players.valuation_history(connection, pid),
                    players.career_seasons(connection, pid, league_only=True))

        def done(data):
            if pid != self.detail_wanted or not self.winfo_exists():   # 그 사이 다른 행을 골랐다면 버린다
                return
            card, valuations, league_rows = data
            self.detail.show(card, valuations, league_rows)
            spot = logic.pitch_spot(card) if card else None
            self.pitch.set(spot)
            self.pitch_note.configure(text=(card.get("sub_position") or "") if card else "")
            self.bars.show(league_rows)

        self.app.jobs.submit("선수 프로필", job, done, quiet=True)

    def select_row(self, row):
        iid = self.tree.get_children()[row]
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)
        return int(iid)

    def open_index(self, index):
        """검색 결과 전체에서 index(0-based) 번째 선수를 연다. 다른 페이지면 그 페이지를 먼저 불러온다."""
        if self.pending or not 0 <= index < self.total:
            return
        page, row = divmod(index, PAGE_SIZE)
        if page != self.page:
            self.search(page, use_last=True, open_index=index)
            return
        self.app.open_career(self.select_row(row), index)

    def selected_pid(self):
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def open_selected(self):
        player_id = self.selected_pid()
        if player_id is None:
            self.app.error(ValueError("선수를 선택해 주세요."))
            return
        self.app.open_career(player_id, self.page * PAGE_SIZE + self.tree.index(self.tree.selection()[0]))

    def add_selected_to_compare(self):
        """선택한 선수를 비교 목록에 더한다 (커리어 화면의 '비교에 추가'와 같이 화면은 그대로, 상태줄로 알림)."""
        player_id = self.selected_pid()
        if player_id is None:
            self.app.error(ValueError("선수를 선택해 주세요."))
            return None
        return self.app.add_to_compare(player_id, self.tree.set(str(player_id), "name"))

    # --- 관심 선수 ☆/★ -----------------------------------------------------------------
    def toggle_favourite(self, player_id) -> bool:
        return self.app.toggle_favourite(self.rows[int(player_id)])

    def toggle_selected_favourite(self):
        player_id = self.selected_pid()
        if player_id is not None:
            self.toggle_favourite(player_id)

    def refresh_stars(self):
        for iid in self.tree.get_children():
            self.tree.set(iid, "star", logic.STAR_ON if self.app.is_favourite(iid) else logic.STAR_OFF)

    def on_click(self, event):
        """'관심' 칸을 누르면 별을 토글한다 (행 선택은 그대로 일어난다)."""
        iid = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if not iid or not column.startswith("#") or column == "#0":
            return None
        shown = self.tree.cget("displaycolumns")
        index = int(column[1:]) - 1
        if 0 <= index < len(shown) and shown[index] == "star":
            self.toggle_favourite(iid)
        return None

    def on_context_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.menu.tk_popup(event.x_root, event.y_root)
