"""저평가 유망주 탭: v2 추천기의 최종 growth 점수(S2+S3) 상위 20명과 추천 이유.

GUI 에는 SQL 이 없다. 기준점 목록·점수·설명은 scouting.services.prospects 가 돌려준다.
"""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from scouting.services import prospects
from .. import logic, theme
from ..common import clear_tree, make_tree

TOP_N = 20
BAR_W, BAR_H = 150, 9
# 사후 두 열이 붙으면 이름·구단 칸이 좁아져 긴 이름이 잘린다. 그때만 줄이는 열(논리 px)과 짧은 제목.
HINDSIGHT_COMPACT = {"rank": 32, "s2": 112, "mult": 58}
S2_HEADING, S2_HEADING_SHORT = "비슷한 선수 3년 평균 상승", "유사 선수 3년 상승"


class ProspectsView(ttk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        self.scale = app.dpi / 96.0
        self.bases: list[dict] = []
        self.base_items: list[tuple[str, dict]] = []
        # (snapshot_id, pos) -> (행, 처음 계산 초). 실제 DB 에서 코호트 하나가 2~5초라 한 번 계산하면 저장해 둔다.
        self.cache: dict[tuple[int, str], tuple[list[dict], float]] = {}
        self.inflight: set[tuple[int, str]] = set()
        self.store: dict = {}         # 서비스의 스냅샷 신호 캐시(prospects.shared_context): 포지션을 바꿔도 다시 읽지 않는다
        self.rows: list[dict] = []
        self.current: tuple[int, str] | None = None     # 표에 보이는 (snapshot_id, pos)
        self.wanted: tuple[int, str] | None = None      # 마지막으로 요청한 (snapshot_id, pos)
        self.loaded = False
        s = self.scale

        head = ttk.Frame(self)
        head.pack(fill="x", padx=14, pady=(12, 0))
        ttk.Label(head, text=logic.PROSPECTS_TITLE, style="Section.TLabel").pack(anchor="w")
        ttk.Label(head, text=logic.PROSPECTS_INTRO, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))

        controls = ttk.Frame(self)
        controls.pack(fill="x", padx=14, pady=(10, 4))
        ttk.Label(controls, text="기준 시점").pack(side="left")
        self.base_var = tk.StringVar()
        self.base_box = ttk.Combobox(controls, textvariable=self.base_var, state="disabled",
                                     width=30, values=())
        self.base_box.pack(side="left", padx=(8, 22))
        self.base_box.bind("<<ComboboxSelected>>", lambda _e: self.run())
        ttk.Label(controls, text="포지션").pack(side="left")
        seg = ttk.Frame(controls)
        seg.pack(side="left", padx=(8, 0))
        self.pos = tk.StringVar(value="FW")
        self.pos_buttons = {}
        for text, code in logic.PROSPECT_POSITIONS:
            btn = ttk.Button(seg, text=text, command=lambda c=code: self.set_pos(c))
            btn.pack(side="left")
            self.pos_buttons[code] = btn
        self.style_pos()
        self.info = ttk.Label(controls, text="", style="Muted.TLabel")
        self.info.pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(4, 12))
        detail_w = round(390 * s)
        # --- 오른쪽: 추천 이유 ----------------------------------------------------------
        self.detail = ttk.Frame(body, style="Surface.TFrame", width=detail_w)
        self.detail.pack(side="right", fill="y", padx=(14, 0))
        self.detail.pack_propagate(False)
        self._build_detail(self.detail, detail_w)

        # --- 왼쪽: 결과 표 ---------------------------------------------------------------
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        columns = (
            ("rank", "순위", 38), ("name", "이름", 126, True), ("age", "나이", 36), ("club", "구단", 116, True),
            ("min", "리그 출전", 70), ("value", "기준 시점 가치", 92), ("s2", S2_HEADING, 150),
            ("s3", "기대 가치 대비", 84), ("peak", "사후 3년 최고", 88), ("mult", "사후 배수", 64),
        )
        self.tree = make_tree(left, columns, height=TOP_N, left=("name", "club"), pad=(0, 0))
        self.tree.column("rank", anchor="center")
        self.tree.heading("rank", anchor="center")
        self.all_columns = tuple(c[0] for c in columns)
        self.base_widths = {c[0]: round(c[2] * s) for c in columns}
        for col in ("name", "club"):         # 사후 열이 붙어도 이름·구단이 사라지지 않게
            self.tree.column(col, minwidth=round(96 * s))
        self.tree.tag_configure("zebra1", background=theme.ZEBRA)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.show_detail())
        self.tree.bind("<Double-1>", self.on_double)
        self.tree.bind("<Return>", lambda _e: self.open_selected())
        self.empty = ttk.Label(self.tree, text=logic.PROSPECTS_EMPTY, style="Empty.TLabel")
        foot = ttk.Frame(left)
        foot.pack(fill="x", pady=(6, 0))
        self.note = ttk.Label(foot, text="", style="Muted.TLabel")
        self.note.pack(side="left")
        ttk.Button(foot, text="커리어 보기", style="Primary.TButton", command=self.open_selected).pack(side="right")
        self.show_hindsight(False)

    # --- 오른쪽 패널 ------------------------------------------------------------------
    def _build_detail(self, frame, width):
        s = self.scale
        wrap = width - round(28 * s)
        pad = {"padx": round(14 * s)}
        ttk.Label(frame, text="추천 이유", style="Section.TLabel", background=theme.PITCH_LINE).pack(
            anchor="w", pady=(round(12 * s), 0), **pad)
        self.d_name = ttk.Label(frame, text="선수를 고르면 이유가 나옵니다.", background=theme.PITCH_LINE,
                                font=self.app.fonts.semibold(11), wraplength=wrap)
        self.d_name.pack(anchor="w", pady=(2, 0), **pad)
        self.d_summary = ttk.Label(frame, text="", background=theme.PITCH_LINE, wraplength=wrap, justify="left")
        self.d_summary.pack(anchor="w", pady=(4, 6), **pad)

        ttk.Label(frame, text="코호트 안 위치 (백분위)", font=self.app.fonts.semibold(9),
                  background=theme.PITCH_LINE, foreground=theme.MUTED).pack(anchor="w", **pad)
        line = self.app.tree_font.metrics("linespace")
        self.row_h = round(line * 1.35)
        self.label_w = round(76 * s)
        self.bar_w, self.bar_h = round(BAR_W * s), max(6, round(BAR_H * s))
        self.bars = tk.Canvas(frame, height=self.row_h * len(logic.BLOCK_LABELS) + 2, background=theme.PITCH_LINE,
                              highlightthickness=0, width=wrap)
        self.bars.pack(anchor="w", pady=(2, 0), **pad)
        ttk.Label(frame, text="이 막대는 설명용입니다(S1). 순위는 아래 두 값(비슷한 선수 상승, 기대 가치 대비)으로 "
                  "정합니다.", style="Muted.TLabel", background=theme.PITCH_LINE, wraplength=wrap,
                  justify="left").pack(anchor="w", pady=(2, 10), **pad)

        ttk.Label(frame, text="비슷한 과거 선수 (가까운 5명)", font=self.app.fonts.semibold(9),
                  background=theme.PITCH_LINE, foreground=theme.MUTED).pack(anchor="w", **pad)
        box = ttk.Frame(frame, style="Surface.TFrame")
        box.pack(fill="x", **pad)
        self.nb_tree = make_tree(
            box, (("name", "이름", 150, True), ("base", "기준 시점", 72), ("age", "나이", 30),
                  ("value", "당시 가치", 60), ("mult", "3년 뒤", 46)),
            height=5, left=("name", "base"), pad=(0, 2))
        for bar in self.nb_tree.master.grid_slaves(column=1):     # 늘 5줄이라 세로 막대가 필요 없다
            bar.grid_remove()
        self.nb_tree.tag_configure("zebra1", background=theme.ZEBRA)
        self.nb_note = ttk.Label(frame, text="", style="Muted.TLabel", background=theme.PITCH_LINE,
                                 wraplength=wrap, justify="left")
        self.nb_note.pack(anchor="w", pady=(4, 10), **pad)

    def draw_bars(self, blocks: dict | None):
        c = self.bars
        c.delete("all")
        font = self.app.fonts.spec("label")
        num = (self.app.fonts.num, 9)
        x0 = self.label_w
        for i, (key, label) in enumerate(logic.BLOCK_LABELS):
            y = i * self.row_h + self.row_h / 2
            c.create_text(0, y, text=label, anchor="w", font=font, fill=theme.INK)
            c.create_rectangle(x0, y - self.bar_h / 2, x0 + self.bar_w, y + self.bar_h / 2, fill=theme.PAPER,
                               outline=theme.RULE)
            if blocks is None:
                continue
            v = max(0.0, min(1.0, float(blocks.get(key, 0.5))))
            if v > 0:
                c.create_rectangle(x0, y - self.bar_h / 2, x0 + self.bar_w * v, y + self.bar_h / 2,
                                   fill=theme.TURF_2, outline="")
            c.create_text(x0 + self.bar_w + round(8 * self.scale), y, text=logic.percent_text(v), anchor="w",
                          font=num, fill=theme.MUTED)

    # --- 기준점 / 포지션 -----------------------------------------------------------
    def on_show(self):
        """탭을 처음 열 때 기준점 목록을 읽고 기본값(최신 여름)으로 점수를 낸다."""
        if self.loaded:
            return
        self.loaded = True
        self.draw_bars(None)

        def done(bases):
            self.bases = bases
            self.base_items = [(logic.base_point_label(b["as_of"], b["kind"]), b) for b in bases]
            self.base_box.configure(values=[label for label, _ in self.base_items],
                                    state="readonly" if bases else "disabled")
            default = next((label for label, b in self.base_items if b["kind"] == "summer"),
                           self.base_items[0][0] if self.base_items else "")
            self.base_var.set(default)
            if bases:
                self.run()
            else:
                self.info.configure(text="v2 기준점 스냅샷이 없습니다 (scripts/build_v2_snapshots.py)")

        self.app.jobs.submit("기준 시점 불러오기", prospects.v2_base_points, done, busy="기준 시점을 불러오는 중",
                             on_error=lambda _e: setattr(self, "loaded", False))

    def base(self) -> dict | None:
        return dict(self.base_items).get(self.base_var.get())

    def select_base(self, snapshot_name: str) -> bool:
        for label, b in self.base_items:
            if b["name"] == snapshot_name:
                self.base_var.set(label)
                return True
        return False

    def set_pos(self, code):
        self.pos.set(code)
        self.style_pos()
        self.run()

    def style_pos(self):
        for code, btn in self.pos_buttons.items():
            btn.configure(style="SegOn.TButton" if code == self.pos.get() else "SegOff.TButton")

    def show_hindsight(self, visible: bool):
        cols = self.all_columns if visible else tuple(c for c in self.all_columns if c not in ("peak", "mult"))
        self.tree.configure(displaycolumns=cols)
        self.tree.heading("s2", text=S2_HEADING_SHORT if visible else S2_HEADING)
        for col in cols:
            width = HINDSIGHT_COMPACT.get(col) if visible else None
            self.tree.column(col, width=round(width * self.scale) if width else self.base_widths[col])

    # --- 점수 ---------------------------------------------------------------------
    def run(self):
        base = self.base()
        if base is None:
            return
        key = (base["snapshot_id"], self.pos.get())
        self.wanted = key
        if key in self.cache:
            rows, elapsed = self.cache[key]
            self.render(base, key[1], rows)
            self.app.set_status(f"저평가 유망주 {len(rows)}명 (저장해 둔 결과, 처음 계산 {elapsed:.1f}초)")
            return
        if key in self.inflight:      # 같은 조건을 이미 계산 중이면 그 결과를 기다린다
            return
        self.inflight.add(key)
        start = time.perf_counter()
        sid, pos = key
        store = self.store

        def done(rows):
            self.inflight.discard(key)
            self.cache[key] = (rows, time.perf_counter() - start)
            if self.wanted == key:          # 그 사이 다른 조건을 고르면 버린다(캐시에는 남긴다)
                self.render(base, pos, rows)

        label = f"{logic.base_point_label(base['as_of'], base['kind'])} {logic.POS_KO[pos]}"
        self.app.jobs.submit(
            "저평가 유망주 계산",
            lambda conn: prospects.undervalued_prospects(conn, sid, pos, top_n=TOP_N,
                                                         ctx=prospects.shared_context(conn, store)), done,
            busy=f"{label} 코호트 점수 계산 중", on_error=lambda _e: self.inflight.discard(key),
            done=lambda rows, t: f"{label}: 저평가 유망주 {len(rows)}명 ({t:.1f}초)")

    def render(self, base, pos, rows):
        self.rows = rows
        self.current = (base["snapshot_id"], pos)
        hindsight = bool(base["hindsight"])
        self.show_hindsight(hindsight)
        clear_tree(self.tree)
        for i, row in enumerate(rows):
            self.tree.insert("", "end", iid=str(row["player_id"]), tags=(f"zebra{i % 2}",),
                             values=logic.prospect_row(row, hindsight=hindsight))
        n = rows[0]["cohort_n"] if rows else 0
        self.info.configure(text=f"{logic.POS_KO[pos]} 코호트 {n:,}명 중 상위 {len(rows)}명" if rows else "")
        if hindsight:
            self.note.configure(text=f"나이는 시즌 시작 기준. {logic.HINDSIGHT_HEADING}: '사후' 두 열은 기준 시점 뒤 "
                                     "3년 동안 실제로 일어난 일이며 점수에는 쓰지 않았습니다.")
        else:
            self.note.configure(text="나이는 시즌 시작 기준. 기준 시점 뒤 3년이 아직 지나지 않아 실제 결과(사후) 열은 "
                                     "숨겼습니다.")
        if rows:
            self.empty.place_forget()
            first = self.tree.get_children()[0]
            self.tree.selection_set(first)
            self.tree.focus(first)
            self.tree.see(first)
        else:
            self.empty.place(relx=0.5, rely=0.3, anchor="center")
            self.show_detail()

    # --- 선택 / 상세 ------------------------------------------------------------------
    def selected_row(self) -> dict | None:
        sel = self.tree.selection()
        if not sel:
            return None
        pid = int(sel[0])
        return next((r for r in self.rows if r["player_id"] == pid), None)

    def show_detail(self):
        row = self.selected_row()
        clear_tree(self.nb_tree)
        if row is None:
            self.d_name.configure(text="선수를 고르면 이유가 나옵니다.")
            self.d_summary.configure(text="")
            self.nb_note.configure(text="")
            self.draw_bars(None)
            return
        self.d_name.configure(text=f"{row['rank']}. {row['name']}")
        lines = [f"{row.get('club_name') or '-'}, {row['age']}세",
                 f"비슷한 과거 선수들은 3년 안에 평균 {logic.multiple_text(row['s2_multiple'])}까지 올랐습니다."]
        if row["expected_value_eur"] is not None:
            lines.append(f"비슷한 기록의 기대 가치 {logic.eur(row['expected_value_eur'])}, 기준 시점 가치 "
                         f"{logic.eur(row['value_eur'])} ({logic.gap_text(row['s3_gap'])}).")
        elif row.get("value_eur") is None:
            lines.append(logic.NO_VALUE_NOTE)
        h = row.get("hindsight")
        if h:
            lines.append(f"결과(사후): 3년 뒤 최고 {logic.eur(h['peak_eur'])}, {logic.multiple_text(h['multiple'])}.")
        self.d_summary.configure(text="\n".join(lines))
        self.draw_bars(row["blocks"])
        for i, nb in enumerate(row["neighbours"]):
            self.nb_tree.insert("", "end", tags=(f"zebra{i % 2}",), values=(
                nb["name"], f"{nb['as_of'][:4]}년 {int(nb['as_of'][5:7])}월", f"{nb['age']}  ",
                logic.eur(nb["value_eur"]) + "  ", logic.multiple_text(nb["multiple"]) + "  "))
        base = next((b for b in self.bases if self.current and b["snapshot_id"] == self.current[0]), None)
        as_of = base["as_of"] if base else ""
        self.nb_note.configure(text=f"이 선수들의 3년 결과는 모두 기준 시점({as_of}) 전에 끝났습니다. "
                                    "기준 시점 이후 정보는 점수에 쓰지 않습니다.")

    def on_double(self, event):
        if self.tree.identify_row(event.y):
            self.open_selected()

    def open_selected(self):
        row = self.selected_row()
        if row is None:
            self.app.error(ValueError("선수를 선택해 주세요."))
            return
        self.app.open_career(row["player_id"], origin="prospects")
