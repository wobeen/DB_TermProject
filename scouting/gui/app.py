"""Application shell for the SCOUT NOTE scouting GUI: sidebar navigation, page header, view stage, status bar."""

from __future__ import annotations

import argparse
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk

from scouting import db
from scouting.cli.main import describe_db_error
from scouting.services import players
from . import components, logic, theme
from .common import BackgroundJobs, friendly_error
from .components import ActionButton, Badge, NavItem, Tooltip, divider, icon
from .dpi import configure_tk_scaling, enable_dpi_awareness

enable_dpi_awareness()

SIDEBAR_W = 232
SIDEBAR_RAIL_W = 76               # 접힌 사이드바: 아이콘만


class ScoutingApp:
    def __init__(self, root: tk.Tk, db_path=None):
        from .views import CareerView, CompareView, FavouritesView, ProspectsView, SearchView

        self.root = root
        self.dpi = configure_tk_scaling(root)
        self.db_path = db.db_path(db_path)
        self.conn = db.connect(self.db_path)
        root.title(f"{logic.BRAND} · {logic.TITLE}")
        s = display_scale = self.dpi / 96.0
        width = min(1440, round(root.winfo_screenwidth() / s * 0.94))
        height = min(900, round(root.winfo_screenheight() / s * 0.9))
        root.geometry(f"{round(width * s)}x{round(height * s)}")
        root.minsize(round(1100 * s), round(700 * s))
        root.configure(background=theme.PAGE)

        self.fonts = theme.resolve_fonts(root)
        self.mpl_fonts = theme.configure_matplotlib(self.fonts)
        self.font = self.fonts.ko
        self._configure_style(root, display_scale)
        root.option_add("*TCombobox*Listbox.font", self.fonts.spec("body"))
        root.option_add("*TCombobox*Listbox.selectBackground", theme.PRIMARY_FILL)
        root.option_add("*TCombobox*Listbox.selectForeground", theme.INK)

        self.cutoff = players.data_cutoff(self.conn)
        self.coverage = players.coverage_summary(self.conn)
        self.nationalities = players.nationalities(self.conn)
        self.leagues = players.domestic_leagues(self.conn)      # 시작할 때 한 번만 읽어 둔다
        # 관심 선수: 메모리에만 둔다 (GUI 는 DB 에 쓰지 않는다). player_id -> 표시용 값, 추가 순서 유지
        self.favourites: dict[int, dict] = {}
        self.favourite_listeners: list = []

        # --- 사이드바: 접기 단추, 로고, 메뉴 (Ctrl+B 로 아이콘만 남긴 좁은 레일로 접힌다) ----------------------
        self.side = side = ttk.Frame(root, style="Side.TFrame", width=round(SIDEBAR_W * s))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        divider(root, vertical=True, height=1).pack(side="left", fill="y")
        top = ttk.Frame(side, style="Side.TFrame")
        top.pack(fill="x", padx=round(12 * s), pady=(round(12 * s), 0))
        self.sidebar_btn = ActionButton(top, kind="Ghost", icon_name="menu", icon_color=theme.MUTED, icon_size=18,
                                        command=self.toggle_sidebar)
        self.sidebar_btn.pack(anchor="e")
        Tooltip(self.sidebar_btn, lambda: "사이드바 펼치기 (Ctrl+B)" if self.sidebar_collapsed
                else "사이드바 접기 (Ctrl+B)")
        self.brand = ttk.Frame(side, style="Side.TFrame")
        self.brand.pack(fill="x", padx=round(22 * s), pady=(round(6 * s), 0))
        ttk.Label(self.brand, image=icon(root, "ball", 44, theme.PRIMARY), style="Brand.TLabel").pack(side="left")
        self.brand_text = ttk.Label(self.brand, text=logic.BRAND.replace(" ", "\n"), style="Brand.TLabel",
                                    justify="left")
        self.brand_text.pack(side="left", padx=(round(12 * s), 0))
        self.brand_sub = ttk.Label(side, text=logic.BRAND_SUB, style="BrandSub.TLabel")
        self.brand_sub.pack(anchor="w", padx=round(22 * s), pady=(round(10 * s), 0))
        self.side_rule = divider(side, vertical=False)
        self.side_rule.pack(fill="x", padx=round(22 * s), pady=round(18 * s))
        self.nav_items: dict[str, NavItem] = {}
        commands = {"search": self.show_search, "prospects": self.show_prospects, "compare": self.show_compare,
                    "favourites": self.show_favourites}
        for key, text, icon_name in logic.NAV_ITEMS:
            item = NavItem(side, text, icon_name, command=commands[key])
            item.pack(fill="x", padx=round(12 * s), pady=(0, round(6 * s)))
            self.nav_items[key] = item
        self.sidebar_collapsed = False     # 이번 실행 동안 기억한다
        for sequence in ("<Control-b>", "<Control-B>"):
            root.bind(sequence, lambda _e: self.toggle_sidebar() or "break")
        self.origin = "search"            # 커리어 화면의 '돌아가기'가 갈 곳
        self.current = "search"

        # --- 본문: 머리말, 화면, 상태줄 ---------------------------------------------------------------
        main = ttk.Frame(root)
        main.pack(side="left", fill="both", expand=True)
        gutter = round(28 * s)
        head = ttk.Frame(main)
        head.pack(fill="x", padx=gutter, pady=(round(22 * s), round(14 * s)))
        badge = Badge(head, logic.data_badge(self.cutoff))
        badge.pack(side="right", anchor="n", pady=(round(4 * s), 0))
        self.title_label = ttk.Label(head, text="", style="Title.TLabel")
        self.title_label.pack(anchor="w")
        self.subtitle_label = ttk.Label(head, text="", style="Subtitle.TLabel")
        self.subtitle_label.pack(anchor="w", pady=(round(2 * s), 0))

        foot = ttk.Frame(main)
        foot.pack(fill="x", side="bottom", padx=gutter, pady=(round(4 * s), round(8 * s)))
        self.status_var = tk.StringVar(value="준비")
        ttk.Label(foot, textvariable=self.status_var, style="Status.TLabel", anchor="w").pack(side="left")
        ttk.Label(foot, text=logic.banner_text(self.cutoff), style="Status.TLabel").pack(side="right")
        self.stage = ttk.Frame(main)
        self.stage.pack(fill="both", expand=True, padx=gutter)
        self.search = SearchView(self, self.stage)
        self.career = CareerView(self, self.stage)
        self.prospects = ProspectsView(self, self.stage)
        self.compare = CompareView(self, self.stage)
        self.favourites_view = FavouritesView(self, self.stage)
        self.views = {"search": self.search, "career": self.career, "prospects": self.prospects,
                      "compare": self.compare, "favourites": self.favourites_view}
        self.jobs = BackgroundJobs(root, self.db_path, self.set_status)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_search()

    def _configure_style(self, root, display_scale):
        style = ttk.Style(root)
        body = tkfont.Font(root=root, font=self.fonts.spec("body"))
        theme.configure_ttk(style, self.fonts, display_scale, body.metrics("linespace"))
        components.install_styles(root, self.fonts, display_scale)
        self.tree_font = body

    # --- 사이드바 접기 ------------------------------------------------------------
    def toggle_sidebar(self):
        self.set_sidebar(not self.sidebar_collapsed)

    def set_sidebar(self, collapsed: bool):
        """접으면 아이콘만 남긴 좁은 레일(활성 메뉴 강조와 툴팁은 그대로). 본문은 pack 이라 늘어난 폭을 바로 쓴다."""
        s = self.dpi / 96.0
        self.sidebar_collapsed = collapsed
        self.side.configure(width=round((SIDEBAR_RAIL_W if collapsed else SIDEBAR_W) * s))
        self.sidebar_btn.pack_configure(anchor="center" if collapsed else "e")
        pad = round((16 if collapsed else 22) * s)
        if collapsed:
            self.brand_text.pack_forget()
            self.brand_sub.pack_forget()
            self.brand.pack_configure(fill="none", padx=0)
        else:
            self.brand.pack_configure(fill="x", padx=pad)
            self.brand_text.pack(side="left", padx=(round(12 * s), 0))
            self.brand_sub.pack(anchor="w", padx=pad, pady=(round(10 * s), 0), after=self.brand)
        self.side_rule.pack_configure(padx=pad)
        for item in self.nav_items.values():
            item.set_compact(collapsed)

    # --- navigation -------------------------------------------------------
    def _mark_nav(self, key):
        for name, item in self.nav_items.items():
            item.set_active(name == key)

    def _show(self, key, nav=None):
        """보이는 화면만 배치한다: 숨은 화면까지 겹쳐 두면 창 크기를 바꿀 때마다 모두 다시 그린다."""
        self.current = key
        self._mark_nav(nav or key)
        for name, view in self.views.items():
            if name == key:
                view.place(relx=0, rely=0, relwidth=1, relheight=1)
            else:
                view.place_forget()
        self.refresh_header()

    def refresh_header(self):
        title, subtitle = self.views[self.current].header_text()
        self.title_label.configure(text=title)
        self.subtitle_label.configure(text=subtitle)

    def show_search(self):
        self.origin = "search"
        self._show("search")
        self.search.refresh_nav()

    def show_prospects(self):
        self.origin = "prospects"
        self._show("prospects")
        self.prospects.on_show()

    def show_compare(self):
        self.origin = "compare"
        self._show("compare")
        self.compare.on_show()

    def show_favourites(self):
        self.origin = "favourites"
        self._show("favourites")
        self.favourites_view.on_show()

    def show_career(self):
        self._show("career", nav=self.origin)
        self.career.refresh_nav()

    def go_back(self):
        """커리어 화면에서 연 곳(검색 / 저평가 유망주 / 선수 비교 / 관심 선수)으로 돌아간다."""
        {"prospects": self.show_prospects, "compare": self.show_compare,
         "favourites": self.show_favourites}.get(self.origin, self.show_search)()

    def open_career(self, player_id: int, index: int | None = None, *, origin: str = "search"):
        """index: 검색 결과 안의 위치(이전/다음 선수용). 검색 없이 열면 None. origin: 돌아갈 화면."""
        self.origin = origin
        self.career.load(player_id, index if origin == "search" else None)
        self.show_career()

    def add_to_compare(self, player_id: int, name: str | None = None) -> str:
        """검색 결과·커리어·관심 선수 화면의 '비교에 추가': 화면은 그대로 두고 상태줄로 알린다 (메뉴에 인원 표시)."""
        return self.compare.add(player_id, name)

    def set_compare_count(self, count: int):
        self.nav_items["compare"].set_text(logic.nav_label(logic.COMPARE_TITLE, count))

    # --- 관심 선수 (메모리에만) ------------------------------------------------------
    def is_favourite(self, player_id) -> bool:
        return int(player_id) in self.favourites

    def toggle_favourite(self, row) -> bool:
        """row: 검색 결과 행이나 player_card (player_id, name, ...). 추가했으면 True."""
        self.favourites, added = logic.toggle_favourite(self.favourites, row)
        name = row.get("name") or f"#{row['player_id']}"
        self.set_status(f"{name}을(를) 관심 선수에 {'추가했습니다' if added else '뺐습니다'} "
                        f"({len(self.favourites)}명, {logic.FAVOURITES_NOTE}).")
        self.nav_items["favourites"].set_text(logic.nav_label(logic.FAVOURITES_TITLE, len(self.favourites)))
        for listener in self.favourite_listeners:
            listener()
        return added

    # --- misc ---------------------------------------------------------------
    def set_status(self, text):
        self.status_var.set(text)

    def error(self, exc):
        text = friendly_error(exc)
        self.set_status(f"오류: {text}")
        if self.root.winfo_viewable():
            messagebox.showerror("오류", text, parent=self.root)

    def close(self):
        try:
            self.conn.close()
        finally:
            self.root.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m scouting.gui", description=logic.TITLE)
    parser.add_argument("--db")
    args = parser.parse_args(argv)
    root = tk.Tk()
    root.withdraw()
    try:
        ScoutingApp(root, args.db)
    except (sqlite3.Error, RuntimeError) as exc:
        messagebox.showerror("DB 오류", describe_db_error(exc, args.db), parent=root)
        root.destroy()
        return 1
    root.deiconify()
    root.mainloop()
    return 0
