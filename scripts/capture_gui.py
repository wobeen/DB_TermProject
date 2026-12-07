"""Capture the GUI report figures (search, career, 저평가 유망주, 선수 비교) from a DB copy, DPI-aware.

--prospects-only: 저평가 유망주 탭 두 장만 찍는다.
--compare-only: 선수 비교 탭 한 장(report/figures/gui_compare.png)만 찍는다.
"""

from __future__ import annotations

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

from scouting.gui import logic
from scouting.gui.app import ScoutingApp


def wait(root, predicate, timeout=180):
    until = time.time() + timeout
    while time.time() < until:
        root.update()
        if predicate():
            return
        time.sleep(.03)
    raise TimeoutError("GUI 작업 제한 시간을 초과했습니다")


def capture(root, path, focus=None):
    root.attributes("-topmost", True)
    root.lift()
    (focus or root).focus_force()      # 팝업을 띄운 입력 칸이 포커스를 잃으면 팝업이 닫힌다
    root.update_idletasks()
    root.update()
    time.sleep(.8)
    root.update_idletasks()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    image = ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height()))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    print(f"{path}: {image.size[0]}x{image.size[1]}")


def grab(root, path):
    root.update()
    time.sleep(.6)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    image = ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height()))
    image.save(path)
    print(f"{path}: {image.size[0]}x{image.size[1]}")


def capture_prospects(app, root, out):
    """저평가 유망주: bt2026 공격수 첫 행(보고서), 과거 겨울 w2019 공격수 + 사후 열(커밋하지 않음)."""
    app.show_prospects()
    view = app.prospects
    wait(root, lambda: bool(view.tree.get_children()) and view.current is not None)
    assert view.base()["name"] == "bt2026" and view.pos.get() == "FW", view.base_var.get()
    view.tree.selection_set(view.tree.get_children()[0])
    capture(root, out / "gui_undervalued.png")
    assert view.select_base("w2019")
    view.run()
    wait(root, lambda: view.current == (view.base()["snapshot_id"], "FW") and bool(view.tree.get_children()))
    assert "peak" in view.tree.cget("displaycolumns")
    capture(root, ROOT / "data" / "tasks" / "gui_undervalued_w2019.png")


# 같은 세대(1998~2003년생)의 잘 알려진 공격 자원. 이름으로 찾아 첫 후보를 쓴다.
COMPARE_NAMES = ("Kylian Mbappé", "Erling Haaland", "Vinicius Junior", "Jude Bellingham")


def capture_compare(app, root, out):
    """선수 비교: 네 명, 나이 기준 시장가치 + 요약 표 + 나이별 표."""
    from scouting.services import players

    for name in COMPARE_NAMES:
        found = players.suggest_players(app.conn, name, limit=1)
        assert found and found[0]["name"] == name, (name, found)
        assert app.add_to_compare(found[0]["player_id"], found[0]["name"]) == "added"
    app.show_compare()
    wait(root, app.compare.ready)
    root.update()
    capture(root, out / "gui_compare.png")


def main():
    prospects_only = "--prospects-only" in sys.argv[1:]
    compare_only = "--compare-only" in sys.argv[1:]
    source = db.db_path()
    out = ROOT / "report" / "figures"
    if not source.is_file():
        raise SystemExit(f"DB가 없습니다: {source}")
    with tempfile.TemporaryDirectory(prefix="scouting-gui-") as temp:
        copied = Path(temp) / "scouting.sqlite"
        shutil.copy2(source, copied)
        root = tk.Tk()
        app = ScoutingApp(root, copied)
        root.geometry("+0+0")   # 화면 밖으로 밀려 아래쪽이 검게 캡처되는 것을 막는다
        root.deiconify()
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        root.update()
        if prospects_only:
            capture_prospects(app, root, out)
            app.close()
            return
        if compare_only:
            capture_compare(app, root, out)
            app.close()
            return

        # 이름 연관검색어 팝업 ("son") — 저장소에 커밋하지 않는다
        entry, auto = app.search.name_entry, app.search.name_auto
        entry.focus_force()
        app.search.name.set("son")
        auto.on_key(type("Key", (), {"keysym": "n"})())
        wait(root, auto.is_open, 30)
        popup_up = auto.is_open()
        grab(root, ROOT / "data" / "tasks" / "gui_suggest.png")      # 창을 건드리지 않고 그대로 찍는다 (팝업이 닫히지 않게)
        print("suggest popup open while capturing:", popup_up, auto.is_open())
        auto.close()
        app.search.name.set("")

        # 프리미어리그(England) -> Liverpool FC, 4-3-3 의 ST: 재직 기간 열이 보인다
        search = app.search
        search.league.set("Premier League (England)")
        search.on_league()
        search.club_pick.set("Liverpool FC")
        search.refresh_club_note()
        search.set_formation("4-3-3")
        search.picker.toggle("ST")
        search.search()
        wait(root, lambda: bool(search.tree.get_children()) and not search.pending)
        capture(root, out / "gui_search.png")

        app.open_career(91845)
        wait(root, lambda: app.career.card is not None)
        capture(root, out / "gui_career.png")

        # 시장가치 선 위 hover 툴팁: Hugo Ekitiké, 2025년 무렵 (저장소에 커밋하지 않는다)
        from datetime import datetime
        import matplotlib.dates as mdates
        from matplotlib.backend_bases import MouseEvent

        app.open_career(709726)
        wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 709726)
        root.update()
        time.sleep(.5)
        career = app.career
        when = mdates.date2num(datetime(2025, 6, 1))
        px, py = career.value_ax.transData.transform((when, 0))
        point = career.val_points[logic.nearest_index(career.val_nums, when)]
        px, py = career.value_ax.transData.transform((mdates.date2num(datetime.fromisoformat(point["date"])),
                                                      point["market_value_eur"] / 1e6))
        career.last_motion = 0
        career.on_motion(MouseEvent("motion_notify_event", career.strip_canvas, px, py))
        grab(root, ROOT / "data" / "tasks" / "gui_hover.png")
        print("hover tooltip:", career.hover_tip.get_text().replace("\n", " | "))
        career.hide_hover()

        # 라벨 겹침 점검용 최악 사례: 유소년·임대 이동이 많은 Jan Oblak (저장소에 커밋하지 않는다)
        app.show_search()
        app.search.reset()
        app.search.name.set("Oblak")
        app.search.search()
        wait(root, lambda: bool(app.search.tree.get_children()) and not app.search.pending
             and (app.search.last_filters or {}).get("name") == "Oblak")
        app.search.select_row(0)
        app.search.open_selected()
        wait(root, lambda: app.career.card is not None and "Oblak" in app.career.card["name"])
        app.career.toggle_all()
        capture(root, ROOT / "data" / "tasks" / "gui_oblak.png")
        capture_prospects(app, root, out)
        capture_compare(app, root, out)
        app.close()


if __name__ == "__main__":
    main()
