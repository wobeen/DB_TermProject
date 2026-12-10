"""Capture the redesigned GUI (SCOUT NOTE) at 1600x1000 logical pixels from a copy of the real DB, DPI-aware.

Writes data/tasks/redesign_{search,career,undervalued,compare,favourites}.png and the search view in more states:
redesign_search_filters.png (filters open, league panel showing), redesign_search_collapsed.png (filters folded to
a one-line summary), redesign_search_sidebar.png (sidebar collapsed to the icon rail) and redesign_search_narrow.png
(league panel at the minimum 1100x700 logical window).

The window is rendered at a fixed 1.5x scale (144 dpi) so that 1600x1000 logical pixels (2400x1500 physical) fit on
the screen even when the monitor runs at 200 %, where 1600x1000 logical would be larger than the display.

--copy PATH: use an existing DB copy instead of copying data/scouting.sqlite again (the GUI only reads it).
--only NAME[,NAME]: capture only some views (search, career, undervalued, compare, favourites).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import ImageGrab

from scouting import db
from scouting.gui.dpi import enable_dpi_awareness

enable_dpi_awareness()

from scouting.gui.app import ScoutingApp
from scouting.services import players

OUT = ROOT / "data" / "tasks"
FIGURES = ROOT / "report" / "figures"
REPORT_VIEWS = ("search", "career", "undervalued", "compare")   # --report: 보고서·README 그림 gui_<이름>.png
to_report = False
LOGICAL = (1600, 1000)
CAPTURE_SCALE = 1.5
VIEWS = ("search", "career", "undervalued", "compare", "favourites")
FOCUS_PLAYER = "Lamine Yamal"                 # 검색·커리어 화면의 선수 (시장가치 이력이 있는 잘 알려진 유망주)
FAVOURITES = ("Lamine Yamal", "Jude Bellingham", "Pau Cubarsí", "Kenan Yıldız", "Warren Zaïre-Emery")
# 같은 세대(1998~2003년생)의 잘 알려진 공격 자원. 이름으로 찾아 첫 후보를 쓴다.
COMPARE_NAMES = ("Kylian Mbappé", "Erling Haaland", "Vinicius Junior", "Jude Bellingham")


def wait(root, predicate, timeout=180):
    until = time.time() + timeout
    while time.time() < until:
        root.update()
        if predicate():
            return
        time.sleep(.03)
    raise TimeoutError("GUI 작업 제한 시간을 초과했습니다")


def capture(root, name):
    """창 영역을 찍는다. 창이 막 다시 그려지는 중이면 검게 찍힐 수 있어, 전체 화면을 찍어 잘라 내고 검으면 다시 찍는다."""
    root.attributes("-topmost", True)
    root.lift()
    root.focus_force()
    for _attempt in range(5):
        root.update_idletasks()
        root.update()
        time.sleep(.8)
        root.update()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        image = ImageGrab.grab().crop((x, y, x + root.winfo_width(), y + root.winfo_height()))
        if image.convert("L").getextrema()[1] > 0:
            break
    path = OUT / f"redesign_{name}.png"
    image.save(path)
    print(f"{path}: {image.size[0]}x{image.size[1]}")
    if to_report and name in REPORT_VIEWS:
        image.save(FIGURES / f"gui_{name}.png")
        print(f"  -> {FIGURES / f'gui_{name}.png'}")


def find(conn, name) -> dict:
    found = players.suggest_players(conn, name, limit=1)
    assert found and found[0]["name"] == name, (name, found)
    return found[0]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--copy", help="이미 만들어 둔 DB 사본 (없으면 임시 폴더에 새로 복사)")
    parser.add_argument("--only", default=",".join(VIEWS))
    parser.add_argument("--report", action="store_true",
                        help="검색·커리어·저평가·비교 화면을 report/figures/gui_<이름>.png 에도 저장한다")
    args = parser.parse_args(argv)
    global to_report
    to_report = args.report
    only = set(args.only.split(","))
    with tempfile.TemporaryDirectory(prefix="scouting-gui-") as temp:
        if args.copy:
            copied = Path(args.copy)
        else:
            source = db.db_path()
            if not source.is_file():
                raise SystemExit(f"DB가 없습니다: {source}")
            copied = Path(temp) / "scouting.sqlite"
            shutil.copy2(source, copied)
        root = tk.Tk()
        root.tk.call("tk", "scaling", CAPTURE_SCALE * 96 / 72)      # ScoutingApp 이 이 값을 화면 배율로 읽는다
        app = ScoutingApp(root, copied)
        scale = app.dpi / 96.0
        root.geometry(f"{round(LOGICAL[0] * scale)}x{round(LOGICAL[1] * scale)}+0+0")
        root.deiconify()
        root.attributes("-topmost", True)
        root.update()
        print(f"scale {scale:.2f}, window {root.winfo_width()}x{root.winfo_height()}")

        # 관심 선수 (이번 실행 동안만): 검색 결과의 ☆ 와 같은 경로로 담는다
        for name in FAVOURITES:
            app.toggle_favourite(players.player_card(app.conn, find(app.conn, name)["player_id"]))

        # 선수 검색: 스페인 국적 + 23세 이하, Lamine Yamal 행을 고르면 오른쪽 프로필과 아래 카드가 채워진다
        search = app.search
        search.u23_chip.invoke()
        search.nat.set("Spain")
        search.search()
        wait(root, lambda: bool(search.tree.get_children()) and not search.pending)
        target = str(find(app.conn, FOCUS_PLAYER)["player_id"])
        assert target in search.tree.get_children(), "Lamine Yamal 이 첫 쪽에 없습니다"
        search.tree.selection_set(target)
        search.tree.see(target)
        wait(root, lambda: search.detail.player_id == int(target) and search.bars.data["seasons"])
        if "search" in only:
            search.set_filters_open(True)
            capture(root, "search")
            search.set_panel("league")
            capture(root, "search_filters")
            search.set_filters_open(False)
            capture(root, "search_collapsed")
            app.set_sidebar(True)
            capture(root, "search_sidebar")
            app.set_sidebar(False)
            root.geometry(f"{round(1100 * scale)}x{round(700 * scale)}")
            search.set_panel("league")
            capture(root, "search_narrow")
            search.set_filters_open(False)
            root.geometry(f"{round(LOGICAL[0] * scale)}x{round(LOGICAL[1] * scale)}")

        if "career" in only:
            search.open_selected()
            wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == int(target))
            capture(root, "career")

        if "undervalued" in only:
            app.show_prospects()
            view = app.prospects
            wait(root, lambda: bool(view.tree.get_children()) and view.current is not None)
            view.tree.selection_set(view.tree.get_children()[0])
            capture(root, "undervalued")

        if "compare" in only:
            for name in COMPARE_NAMES:
                item = find(app.conn, name)
                assert app.add_to_compare(item["player_id"], item["name"]) == "added"
            app.show_compare()
            wait(root, app.compare.ready)
            capture(root, "compare")

        if "favourites" in only:
            app.show_favourites()
            capture(root, "favourites")
        app.close()


if __name__ == "__main__":
    main()
