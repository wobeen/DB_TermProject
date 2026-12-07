"""Application shell for the Tkinter player career explorer."""

from __future__ import annotations

import argparse
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk

from scouting import db
from scouting.cli.main import describe_db_error
from scouting.services import players
from . import logic, theme
from .common import BackgroundJobs, friendly_error
from .dpi import configure_tk_scaling, enable_dpi_awareness

enable_dpi_awareness()


class ScoutingApp:
    def __init__(self, root: tk.Tk, db_path=None):
        from .views import CareerView, CompareView, ProspectsView, SearchView

        self.root = root
        self.dpi = configure_tk_scaling(root)
        self.db_path = db.db_path(db_path)
        self.conn = db.connect(self.db_path)
        root.title(logic.TITLE)
        display_scale = self.dpi / 96.0
        root.geometry(f"{round(1280 * display_scale)}x{round(800 * display_scale)}")
        root.minsize(round(960 * display_scale), round(650 * display_scale))
        root.configure(background=theme.PAPER)

        self.fonts = theme.resolve_fonts(root)
        self.mpl_fonts = theme.configure_matplotlib(self.fonts)
        self.font = self.fonts.ko
        self._configure_style(root, display_scale)
        root.option_add("*TCombobox*Listbox.font", self.fonts.spec("body"))
        root.option_add("*TCombobox*Listbox.selectBackground", theme.CARD_YELLOW)
        root.option_add("*TCombobox*Listbox.selectForeground", theme.INK)

        self.cutoff = players.data_cutoff(self.conn)
        self.coverage = players.coverage_summary(self.conn)
        self.nationalities = players.nationalities(self.conn)
        self.leagues = players.domestic_leagues(self.conn)      # 시작할 때 한 번만 읽어 둔다

        band = ttk.Frame(root, style="Band.TFrame")
        band.pack(fill="x")
        ttk.Label(band, text=logic.TITLE, style="Band.TLabel").pack(side="left", padx=14, pady=8)
        tabs = ttk.Frame(band, style="Band.TFrame")
        tabs.pack(side="left", padx=(10, 0), fill="y")
        self.tab_buttons = {}
        for key, text, command in (("search", "선수 검색", self.show_search),
                                   ("prospects", logic.PROSPECTS_TITLE, self.show_prospects),
                                   ("compare", logic.COMPARE_TITLE, self.show_compare)):
            button = ttk.Button(tabs, text=text, style="TabOff.TButton", command=command, takefocus=0)
            button.pack(side="left", fill="y", padx=(0, 2))
            self.tab_buttons[key] = button
        self.origin = "search"            # 커리어 화면의 '돌아가기'가 갈 곳
        ttk.Label(band, text=logic.banner_text(self.cutoff), style="BandSmall.TLabel").pack(
            side="right", padx=14)

        self.status_var = tk.StringVar(value="준비")
        ttk.Label(root, textvariable=self.status_var, style="Muted.TLabel", anchor="w").pack(
            fill="x", side="bottom", padx=12, pady=3)
        ttk.Separator(root, orient="horizontal").pack(fill="x", side="bottom")
        self.stage = ttk.Frame(root)
        self.stage.pack(fill="both", expand=True)
        self.search = SearchView(self, self.stage)
        self.career = CareerView(self, self.stage)
        self.prospects = ProspectsView(self, self.stage)
        self.compare = CompareView(self, self.stage)
        for view in (self.search, self.career, self.prospects, self.compare):
            view.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.jobs = BackgroundJobs(root, self.db_path, self.set_status)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_search()

    def _configure_style(self, root, display_scale):
        style = ttk.Style(root)
        body = tkfont.Font(root=root, font=self.fonts.spec("body"))
        theme.configure_ttk(style, self.fonts, display_scale, body.metrics("linespace"))
        self.tree_font = body

    # --- navigation -------------------------------------------------------
    def _mark_tab(self, key):
        for name, button in self.tab_buttons.items():
            button.configure(style="TabOn.TButton" if name == key else "TabOff.TButton")

    def show_search(self):
        self.origin = "search"
        self._mark_tab("search")
        self.search.tkraise()
        self.search.refresh_nav()

    def show_prospects(self):
        self.origin = "prospects"
        self._mark_tab("prospects")
        self.prospects.tkraise()
        self.prospects.on_show()

    def show_compare(self):
        self.origin = "compare"
        self._mark_tab("compare")
        self.compare.tkraise()
        self.compare.on_show()

    def show_career(self):
        self._mark_tab(self.origin)
        self.career.tkraise()
        self.career.refresh_nav()

    def go_back(self):
        """커리어 화면에서 연 곳(검색 / 저평가 유망주 / 선수 비교)으로 돌아간다."""
        {"prospects": self.show_prospects, "compare": self.show_compare}.get(self.origin, self.show_search)()

    def open_career(self, player_id: int, index: int | None = None, *, origin: str = "search"):
        """index: 검색 결과 안의 위치(이전/다음 선수용). 검색 없이 열면 None. origin: 돌아갈 화면."""
        self.origin = origin
        self.career.load(player_id, index if origin == "search" else None)
        self.show_career()

    def add_to_compare(self, player_id: int, name: str | None = None) -> str:
        """검색 결과·커리어 화면의 '비교에 추가': 화면은 그대로 두고 상태줄로 알린다 (탭 이름에 인원 표시)."""
        return self.compare.add(player_id, name)

    def set_compare_count(self, count: int):
        self.tab_buttons["compare"].configure(
            text=f"{logic.COMPARE_TITLE} ({count})" if count else logic.COMPARE_TITLE)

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
