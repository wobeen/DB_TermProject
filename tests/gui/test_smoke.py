import time
import tkinter as tk

import pytest

from scouting.gui import theme
from scouting.gui.app import ScoutingApp


@pytest.fixture(scope="module")
def tk_root():
    """모듈 하나에 Tk 하나만 만든다 (같은 프로세스에서 Tk 를 거듭 만들고 없애면 가끔 tcl_findLibrary 오류가 난다)."""
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk 디스플레이를 초기화할 수 없음: {exc}")
    root.withdraw()
    yield root
    root.destroy()


def _show(root):
    root.deiconify()
    root.update()


def _wait_mapped(root, widget, timeout=10):
    """창이 막 만들어졌을 때 OS 가 위젯을 실제로 띄우기(map)까지 걸리는 시간을 기다린다. 부하가 크면 1초를 넘긴다."""
    until = time.time() + timeout
    while time.time() < until and not widget.winfo_ismapped():
        root.update()
        time.sleep(.01)
    assert widget.winfo_ismapped()


def _type(root, auto, text, entry_var):
    """입력 칸에 글자를 넣은 것처럼 연관검색어 흐름을 돌린다 (150 ms 디바운스 포함).

    사람은 화면에 보이는 칸에만 입력하므로 먼저 칸이 map 되기를 기다린다. 기다리지 않으면 부하가 큰 기계에서
    디바운스가 map 보다 먼저 끝나고, show() 가 '보이지 않는 칸'으로 보고 팝업을 닫는다.
    """
    _wait_mapped(root, auto.entry)
    entry_var.set(text)
    auto.last_text = ""                                        # 새로 입력한 것처럼
    auto.on_key(type("Key", (), {"keysym": "x"})())
    until = time.time() + 5
    while time.time() < until and not auto.is_open():
        root.update()
        time.sleep(.01)
    assert auto.is_open()


def _motion(canvas, ax, x, y):
    """데이터 좌표 (x, y) 위에서 마우스가 움직인 것처럼 matplotlib 이벤트를 만든다."""
    from matplotlib.backend_bases import MouseEvent

    px, py = ax.transData.transform((x, y))
    return MouseEvent("motion_notify_event", canvas, px, py)


def _dispose(app):
    """앱이 만든 위젯과 DB 연결만 정리하고 root 는 남긴다."""
    app.conn.close()
    for child in app.root.winfo_children():
        child.destroy()


def _wait(root, predicate, timeout=10):
    until = time.time() + timeout
    while time.time() < until and not predicate():
        root.update()
        time.sleep(.01)
    if not predicate() and getattr(predicate, "__self__", None) is not None:
        w, chain = predicate.__self__, []
        while w is not None:
            chain.append(f"{w.winfo_class()} mapped={w.winfo_ismapped()} mgr={w.winfo_manager()} "
                         f"geo={w.winfo_width()}x{w.winfo_height()}+{w.winfo_x()}+{w.winfo_y()}")
            w = w.master
        raise AssertionError("DIAG " + " | ".join(chain) + f" root={root.state()} {root.winfo_geometry()}")
    assert predicate()


def test_search_open_career_and_back(career_path, tk_root):
    root = tk_root
    app = ScoutingApp(root, career_path)
    try:
        assert app.cutoff["game"] == "2025-06-01"
        app.search.nat.set("Korea, South")
        app.search.search()
        _wait(root, lambda: len(app.search.tree.get_children()) == 2)
        assert app.search.count.cget("text") == "2명"
        app.search.tree.selection_set("301")
        app.search.open_selected()
        _wait(root, lambda: app.career.card is not None)
        assert app.career.card["name"] == "Career Guy" and app.career.index == 0
        assert len(app.career.transfer_tree.get_children()) == 4
        # 시즌 표는 시즌·구단별 부모 행 한 줄씩(기본 접힘), 자식이 대회별 행
        tree = app.career.season_tree
        parents = tree.get_children()
        assert [(tree.item(p, "text"), tree.set(p, "club")) for p in parents] == [
            ("＋ 2023/24", "Alpha FC"), ("＋ 2024/25", "Beta United"), ("＋ 2025/26", "Alpha FC")]
        assert not any(tree.item(p, "open") for p in parents)
        assert len(tree.get_children(parents[0])) == 2
        app.career.toggle_item(parents[0])                       # 한 시즌만 펼치기
        assert tree.item(parents[0], "open") and tree.item(parents[0], "text") == "－ 2023/24"
        assert not tree.item(parents[1], "open")
        app.career.toggle_all()
        assert all(tree.item(p, "open") for p in tree.get_children())
        assert all(tree.item(p, "text").startswith("－ ") for p in tree.get_children())
        app.career.seg_buttons["league"].invoke()               # 두 칸 토글
        assert str(app.career.seg_buttons["league"].cget("style")) == "SegOn.TButton"
        assert str(app.career.seg_buttons["all"].cget("style")) == "SegOff.TButton"
        assert len(tree.get_children()) == 2
        # 검색으로 돌아가도 결과가 남고, 다음 선수는 검색 결과의 다음 행이다
        app.show_search()
        assert len(app.search.tree.get_children()) == 2
        app.career.step(1)
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 303)
        assert app.career.index == 1 and app.career.pos_label.cget("text") == "2 / 2"
        assert str(app.career.next_btn.cget("state")) == "disabled"
        app.career.step(-1)
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 301)
        assert str(app.career.prev_btn.cget("state")) == "disabled"
        # 검색 없이 연 커리어에는 이전/다음 선수 버튼이 없다
        app.open_career(302)
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 302)
        assert not app.career.prev_btn.winfo_ismapped() and app.career.index is None
    finally:
        _dispose(app)


def test_next_player_crosses_page_boundary(career_path, tk_root):
    from scouting.db import connect

    conn = connect(career_path)
    for i in range(22):     # 301, 303 + 22 = 24명, 이름순(가치 없음)으로 정렬되며 301 은 가치가 있어 맨 앞
        conn.execute("INSERT INTO player (player_id, name, date_of_birth, position, country_of_citizenship) "
                     "VALUES (?,?,?,?,?)", (400 + i, f"Zed {i:02d}", "2001-01-01", "Attack", "Korea, South"))
    conn.commit()
    conn.close()
    root = tk_root
    app = ScoutingApp(root, career_path)
    try:
        app.search.nat.set("Korea, South")
        app.search.search()
        _wait(root, lambda: len(app.search.tree.get_children()) == 20)
        assert app.search.total == 24
        app.search.select_row(19)                               # 1페이지의 20번째
        app.search.open_selected()
        twentieth = int(app.search.tree.selection()[0])
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == twentieth)
        assert app.career.index == 19 and app.career.pos_label.cget("text") == "20 / 24"
        app.career.step(1)                                      # 2페이지 첫 행 = 21번째
        _wait(root, lambda: app.career.index == 20 and app.career.card is not None
              and app.career.card["player_id"] != twentieth)
        assert app.search.page == 1
        assert app.career.card["player_id"] == int(app.search.tree.get_children()[0])
        assert app.career.pos_label.cget("text") == "21 / 24"
        app.career.step(-1)                                     # 다시 1페이지 20번째
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == twentieth)
        assert app.search.page == 0 and app.career.index == 19
    finally:
        _dispose(app)


def test_name_suggestions_open_career_on_accept(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        auto = app.search.name_auto
        _type(root, auto, "guy", app.search.name)
        assert [i["player_id"] for i in auto.items] == [301, 302]
        assert auto.listbox.get(0) == "Career Guy  ST 공격수 · Alpha FC  2000"
        auto.on_down(None)                                     # 첫 줄 강조
        assert auto.index == 0
        auto.on_return(None)                                   # 선택하면 그 선수의 커리어가 바로 열린다
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 301)
        assert not auto.is_open() and app.career.index is None
        # 고르지 않은 Enter 는 팝업만 닫고 일반 검색으로 넘어간다 (Esc 는 닫기만)
        app.show_search()
        _type(root, auto, "guy", app.search.name)
        assert auto.on_escape(None) == "break" and not auto.is_open()
        _type(root, auto, "guy", app.search.name)
        assert auto.on_return(None) is None and not auto.is_open()
        # 한 글자는 제안하지 않는다
        app.search.name.set("g")
        auto.last_text = ""
        auto.on_key(type("Key", (), {"keysym": "g"})())
        root.update()
        assert not auto.is_open()
    finally:
        _dispose(app)


def test_stale_suggestions_are_dropped(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        auto = app.search.name_auto
        app.search.name.set("guy")
        auto.deliver(auto.token + 5, "guy", [{"player_id": 1}])          # 토큰이 다른 오래된 결과
        assert not auto.is_open()
        auto.token += 1
        auto.deliver(auto.token, "something else", [{"player_id": 1}])   # 입력이 이미 바뀐 결과
        assert not auto.is_open()
    finally:
        _dispose(app)


def test_nationality_autocomplete_and_invalid_value_blocks_search(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        assert s.open_panel is None and not s.panel.winfo_ismapped()          # 필터 패널은 처음에 접혀 있다
        s.chips["nat"].invoke()                                # 국적 칩을 누르면 국적 패널이 펼쳐진다
        assert s.open_panel == "nat" and s.chips["nat"].instate(["selected"])
        _type(root, s.nat_auto, "kor", s.nat)
        assert s.nat_auto.items == ["Korea, South"]
        s.nat_auto.on_down(None)
        s.nat_auto.on_tab(None)                                # Tab 은 고른 항목을 받아들인다
        assert s.nat.get() == "Korea, South" and s.chips["nat"].cget("text") == "국적 Korea, South"
        s.set_panel(None)                                      # 접힌 상태에서 잘못된 값으로 검색하면 패널이 다시 열린다
        s.nat.set("sds")                                       # 목록에 없는 값
        s.search()
        root.update()
        assert s.nat_error.winfo_manager() == "pack" and s.nat_error.cget("text") == "국적 목록에서 골라 주세요"
        assert s.open_panel == "nat"
        assert not s.tree.get_children() and not s.pending       # 검색하지 않았다
        s.nat.set("한국")                                        # 한글 별칭은 정식 이름으로 풀린다
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        assert s.nat.get() == "Korea, South" and s.nat_error.winfo_manager() == ""
    finally:
        _dispose(app)


def test_club_suggestions_fill_field(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        s.chips["league"].invoke()                             # 구단 이름 칸은 리그 칩의 패널에 있다
        _type(root, s.club_auto, "gam", s.club)
        assert s.club_auto.items[0]["name"] == "Gamma SC"
        s.club_auto.accept(0)
        assert s.club.get() == "Gamma SC" and s.chips["league"].cget("text") == "구단 'Gamma SC'"
        s.chips["league"].invoke()                             # 같은 칩을 다시 누르면 접힌다
        assert s.open_panel is None and s.chips["league"].instate(["selected"])     # 조건이 걸려 있으면 강조 유지
        s.search()                                              # 구단 칸은 일반 부분 일치 검색으로 이어진다
        _wait(root, lambda: len(s.tree.get_children()) == 2)
    finally:
        _dispose(app)


def test_formation_picker_filters_by_position(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        s.set_formation("4-3-3")
        assert len(s.picker.slots) == 11
        s.picker.toggle("AMR")
        s.picker.toggle("ST")
        assert s.picker.codes() == ["AMR", "ST"] and s.picked_label.cget("text") == "선택한 포지션: AMR, ST"
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        codes = {s.tree.item(i, "values")[1].split()[0] for i in s.tree.get_children()}
        assert codes == {"AMR", "ST"}
        s.picker.toggle("ST")                                  # 선택 해제
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 1)
        assert s.tree.item(s.tree.get_children()[0], "values")[1] == "AMR 공격수"
        # 캔버스의 점을 직접 눌러도 같은 코드가 토글된다 (CB 는 두 점이지만 한 번만 선택)
        s.picker.clear()
        x, y = next((x, y) for code, x, y in s.picker.slots if code == "AMR")
        s.picker.on_click(type("Click", (), {"x": int(x), "y": int(y)})())
        assert s.picker.codes() == ["AMR"]
        s.picker.on_click(type("Click", (), {"x": int(x), "y": int(y)})())
        assert s.picker.codes() == []
        cb = [(x, y) for code, x, y in s.picker.slots if code == "CB"]
        assert len(cb) == 2
        s.picker.on_click(type("Click", (), {"x": int(cb[1][0]), "y": int(cb[1][1])})())
        assert s.picker.codes() == ["CB"]
        s.set_formation("")                                    # 포메이션을 끄면 선택이 사라지고 필터도 없다
        assert s.picker.codes() == [] and s.picker.slots == []
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 3)
    finally:
        _dispose(app)


def test_league_club_pick_and_tenure_column(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        assert str(s.club_box.cget("state")) == "disabled"                  # 리그를 고르기 전에는 비활성
        assert "재직 기간" not in [s.tree.heading(c, "text") for c in s.tree.cget("displaycolumns")]
        s.league.set("Premier League (England)")
        s.on_league()
        assert str(s.club_box.cget("state")) == "readonly"
        assert list(s.club_box.cget("values")) == ["리그 전체", "Alpha FC", "Beta United", "Gamma SC"]
        s.club_pick.set("Alpha FC")
        s.refresh_club_note()
        assert s.club_note.cget("text") == "적용: Alpha FC (구단 선택)"
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        shown = [s.tree.heading(c, "text") for c in s.tree.cget("displaycolumns")]
        assert shown[shown.index("소속") + 1] == "재직 기간"                    # 소속(현재 구단) 바로 뒤
        tenures = {int(i): s.tree.set(i, "tenure") for i in s.tree.get_children()}
        assert tenures == {301: "2022-07 ~ 2024-07", 302: "2023-09 ~ 2023-09"}       # 2013/14 이후 출전 기반은 표시 없음
        s.club_pick.set("리그 전체")                                           # 리그 전체 -> 그 리그 구단 전부
        s.refresh_club_note()
        assert s.club_note.cget("text") == "적용: Premier League (England) 전체 구단"
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 3)
        assert all(s.tree.set(i, "tenure") not in ("", "-") for i in s.tree.get_children())
        s.club.set("Gamma")                                                    # 이름 일부가 리그 전체보다 우선
        s.refresh_club_note()
        assert "이름에 'Gamma'" in s.club_note.cget("text")
        s.club_pick.set("Alpha FC")                                            # 직접 고른 구단이 이름 일부보다 우선
        s.refresh_club_note()
        assert s.club_note.cget("text") == "적용: Alpha FC (구단 선택)"
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        s.reset()                                                              # 초기화하면 구단 조건과 열이 사라진다
        assert str(s.club_box.cget("state")) == "disabled" and s.league.get() == "전체"
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 3)
        assert "tenure" not in s.tree.cget("displaycolumns")
        s.club.set("nosuchclub")
        s.search()
        _wait(root, lambda: s.total == 0 and not s.pending)
    finally:
        _dispose(app)


def test_value_hover_tooltip_and_block_tooltip(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        c = app.career
        app.open_career(301)
        _wait(root, lambda: c.card is not None)
        root.update()
        num = lambda day: __import__("matplotlib.dates", fromlist=["date2num"]).date2num(
            __import__("datetime").datetime.fromisoformat(day))
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.value_ax, num("2025-04-20"), 12.0))     # 2025-05-01 점에 가장 가깝다
        text = c.hover_tip.get_text()
        assert c.hover_tip.get_visible() and c.hover_marker.get_visible() and c.hover_line.get_visible()
        assert text.split("\n") == ["2025-05-01 (2024/25)", "€12.0M", "Alpha FC"]
        assert tuple(c.hover_marker.get_xdata()) == (num("2025-05-01"),)
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.value_ax, num("2023-02-01"), 3.0))      # 2023-01-01 점
        assert c.hover_tip.get_text().split("\n")[:2] == ["2023-01-01 (2022/23)", "€3.0M"]
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.strip_ax, num("2023-06-01"), 0.5))      # 띠 블록 위
        assert c.strip_tip.get_visible() and not c.hover_tip.get_visible()
        assert c.strip_tip.get_text() == "Alpha FC / 2022-07 ~ 2024-07 (2년)"
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.strip_ax, num("2024-12-01"), 0.5))
        assert c.strip_tip.get_text() == "Beta United / 2024-07 ~ 현재 (11개월)"
        c.last_motion = 0
        c.on_motion(type("Leave", (), {"inaxes": None, "xdata": None})())            # 축 밖으로 나가면 모두 숨김
        assert not any(a.get_visible() for a in (c.hover_marker, c.hover_line, c.hover_tip, c.strip_tip))
        c.on_motion(_motion(c.strip_canvas, c.value_ax, num("2025-04-20"), 12.0))     # 30 fps 제한: 바로 다음 이벤트는 무시
        assert not c.hover_tip.get_visible()
    finally:
        _dispose(app)


def test_hover_tooltips_do_not_move_the_axes(career_path, tk_root):
    """툴팁이 constrained layout 에 들어가면 커서를 올릴 때마다 띠·축이 들썩인다."""
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        c = app.career
        app.open_career(301)
        _wait(root, lambda: c.card is not None)
        root.update()
        num = lambda day: __import__("matplotlib.dates", fromlist=["date2num"]).date2num(
            __import__("datetime").datetime.fromisoformat(day))

        def positions():
            c.strip_fig.canvas.draw()
            return [tuple(round(v, 3) for v in ax.get_position().bounds) for ax in (c.strip_ax, c.value_ax)]

        before = positions()
        for ax, day, y in ((c.strip_ax, "2023-06-01", 0.5), (c.value_ax, "2025-04-20", 12.0)):
            c.last_motion = 0
            c.on_motion(_motion(c.strip_canvas, ax, num(day), y))
            assert c.strip_tip.get_visible() or c.hover_tip.get_visible()
            assert positions() == before
    finally:
        _dispose(app)


def test_season_link_between_chart_and_table(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        c = app.career
        app.open_career(301)
        _wait(root, lambda: c.card is not None)
        root.update()
        num = lambda day: __import__("matplotlib.dates", fromlist=["date2num"]).date2num(
            __import__("datetime").datetime.fromisoformat(day))
        tree = c.season_tree
        parents = tree.get_children()
        assert [c.season_names[p] for p in parents] == ["2023/24", "2024/25", "2025/26"]
        # 차트 -> 표: 2025-05-01 점(2024/25 시즌)에 hover 하면 그 시즌 행만 표시되고 선택은 그대로
        assert not tree.selection()
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.value_ax, num("2025-04-20"), 12.0))
        assert "hl" in tree.item(parents[1], "tags") and tree.item(parents[1], "text").startswith("▌")
        assert "hl" not in tree.item(parents[0], "tags") and "hl" not in tree.item(parents[2], "tags")
        assert not tree.selection()                                    # 선택은 건드리지 않는다
        c.last_motion = 0
        c.on_motion(_motion(c.strip_canvas, c.strip_ax, num("2023-10-01"), 0.5))      # 띠 위: 날짜의 시즌 2023/24
        assert "hl" in tree.item(parents[0], "tags") and "hl" not in tree.item(parents[1], "tags")
        c.last_motion = 0
        c.on_motion(type("Leave", (), {"inaxes": None, "xdata": None})())            # 나가면 표시 해제
        assert not any("hl" in tree.item(p, "tags") for p in parents)
        assert not tree.item(parents[0], "text").startswith("▌")
        # 표 -> 차트: 행을 선택하면 시장가치 축에 그 시즌 띠(2024/25)가 생기고, 선택을 해제하면 사라진다
        assert not c.season_band.get_visible()
        tree.selection_set(parents[1])
        root.update()
        assert c.season_band.get_visible()
        assert c.season_band.get_x() == num("2024-07-01") and c.season_band.get_width() == num("2025-07-01") - num("2024-07-01")
        tree.selection_remove(parents[1])
        root.update()
        assert not c.season_band.get_visible()
        c.set_table_hover("2023/24")                                     # 행 위에 마우스만 올려도 띠
        assert c.season_band.get_visible() and c.season_band.get_x() == num("2023-07-01")
        c.set_table_hover(None)
        assert not c.season_band.get_visible()
    finally:
        _dispose(app)


def test_strip_is_drawn_without_gaps_and_axis_has_season_labels(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        c = app.career
        app.open_career(301)
        _wait(root, lambda: c.card is not None)
        root.update()
        bars = [coll for coll in c.strip_ax.collections if coll.get_facecolor().shape[0] == 1
                and coll.get_paths() and len(coll.get_paths()[0].vertices) >= 4]
        spans = sorted((p.get_paths()[0].vertices[:, 0].min(), p.get_paths()[0].vertices[:, 0].max())
                       for p in bars if p.get_linewidth().size and p.get_linewidth()[0] == 0)
        assert spans, "블록이 그려지지 않았다"
        for (_a0, a1), (b0, _b1) in zip(spans, spans[1:]):
            assert a1 == b0                                           # 그려진 블록도 서로 맞닿는다
        # 가장자리 여백(흰 테두리)이 없다
        assert all(p.get_linewidth()[0] == 0 for p in bars if p.get_linewidth().size)
        labels = [t.get_text() for t in c.value_ax.get_xticklabels()]
        assert labels and all("/" in text and len(text) == 5 for text in labels)          # '24/25' 꼴 시즌 라벨
    finally:
        _dispose(app)


def test_keyboard_alternative_to_hover(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        c = app.career
        app.open_career(301)
        _wait(root, lambda: c.card is not None)
        root.update()
        assert str(c.strip_canvas.get_tk_widget().cget("takefocus")) == "1"
        c.key_hover(1)                                              # 처음 누르면 가장 최근 점 (2025-05-01)
        assert c.hover_tip.get_visible() and c.hover_tip.get_text().split("\n")[0] == "2025-05-01 (2024/25)"
        assert any("hl" in c.season_tree.item(p, "tags") for p in c.season_tree.get_children())   # 표 연동도 같다
        c.key_hover(-1)
        assert c.hover_tip.get_text().split("\n")[0] == "2023-01-01 (2022/23)"
        c.key_hover(-1)                                             # 맨 앞에서 멈춘다
        assert c.hover_tip.get_text().split("\n")[0] == "2023-01-01 (2022/23)"
        c.key_hover(1)
        assert c.hover_tip.get_text().split("\n")[0] == "2025-05-01 (2024/25)"
        c.hide_hover()                                              # Esc / 포커스 이동과 같은 동작
        assert not c.hover_tip.get_visible() and c.key_index is None
    finally:
        _dispose(app)


@pytest.fixture()
def v2_path(tmp_path):
    """v2 추천기 테스트 세계(tests/v2/conftest.py)를 GUI 가 여는 DB 파일로 만든다."""
    from scouting.db import apply_sql, connect
    from tests.v2.conftest import build_world

    path = tmp_path / "v2gui.sqlite"
    conn = connect(path)
    apply_sql(conn)
    build_world(conn)
    conn.close()
    return path


def test_prospects_tab_select_open_career_and_back(v2_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, v2_path)
    try:
        view = app.prospects
        assert app.nav_items["search"].active
        app.nav_items["prospects"].invoke()
        assert app.nav_items["prospects"].active and not app.nav_items["search"].active
        _wait(root, lambda: bool(view.tree.get_children()))
        # 기본 기준점 = 최신 여름(bt2018), 공격수. 원래 스냅샷 이름은 보이지 않는다.
        assert view.base_var.get() == "2018년 7월 (2017/18 시즌 종료 후)"
        assert all("bt" not in v and "w20" not in v for v in view.base_box.cget("values"))
        assert view.pos.get() == "FW" and str(view.pos_buttons["FW"].cget("style")) == "SegOn.TButton"
        assert len(view.tree.get_children()) == 12
        assert "peak" not in view.tree.cget("displaycolumns")     # 3년이 지나지 않음: 사후 열 숨김
        assert "숨겼습니다" in view.note.cget("text")
        # 첫 행이 선택되고 추천 이유가 채워진다
        first = view.tree.get_children()[0]
        assert view.tree.selection() == (first,)
        assert view.d_name.cget("text").startswith("1. P")
        assert len(view.nb_tree.get_children()) == 5
        assert "2018-07-01" in view.nb_note.cget("text")
        assert view.bars.find_all()
        second = view.tree.get_children()[1]
        view.tree.selection_set(second)
        root.update()
        assert view.d_name.cget("text").startswith("2. P")
        # 더블클릭하면 커리어가 열리고, 돌아가기는 이 탭으로
        view.tree.see(second)
        root.update()
        x, y, w, h = view.tree.bbox(second, "name")
        view.on_double(type("Event", (), {"x": x + w // 2, "y": y + h // 2})())
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == int(second))
        assert app.career.back_btn.cget("text") == "저평가 유망주로" and app.career.index is None
        assert app.nav_items["prospects"].active                   # 커리어 화면에서도 연 곳의 메뉴가 활성
        app.go_back()
        assert app.origin == "prospects" and view.tree.selection() == (second,)
        # 과거 기준점(bt2015): 사후 결과 열이 보인다
        assert view.select_base("bt2015")
        view.run()
        _wait(root, lambda: view.current == (view.base()["snapshot_id"], "FW") and bool(view.tree.get_children()))
        assert "peak" in view.tree.cget("displaycolumns") and "사후" in view.note.cget("text")
        assert view.tree.set(view.tree.get_children()[0], "mult").strip().startswith("×")
        # 빈 코호트는 바로 안내
        view.set_pos("GK")
        _wait(root, lambda: view.current is not None and view.current[1] == "GK")
        _wait(root, view.empty.winfo_ismapped)                                 # OS 가 띄울 때까지 (부하가 크면 늦다)
        assert not view.tree.get_children()
        # 검색 탭으로 돌아가기
        app.nav_items["search"].invoke()
        assert app.nav_items["search"].active
        app.open_career(200)
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 200)
        assert app.career.back_btn.cget("text") == "검색 결과로"
    finally:
        _dispose(app)


def test_compare_tab_add_remove_limits_and_career_roundtrip(career_path, tk_root):
    from scouting.db import connect
    from tests.gui.career_synth import add_player, add_val

    conn = connect(career_path)
    add_val(conn, 302, "2023-06-01", 2_000_000)                 # 차트 선이 셋이 되도록 302·303 에도 시장가치
    add_val(conn, 303, "2024-06-01", 1_000_000)
    add_player(conn, 310, "Extra One", "2001-01-01")
    add_player(conn, 311, "Extra Two", "2002-01-01")
    conn.commit()
    conn.close()
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        view = app.compare
        app.nav_items["compare"].invoke()
        root.update()
        assert app.nav_items["compare"].active
        _wait(root, view.empty.winfo_ismapped)                                 # 2명 전에는 빈 화면
        assert "2명 이상" in view.empty.cget("text")
        # 이름 칸(연관검색어)으로 두 명
        for text, pid in (("career guy", 301), ("other guy", 302)):
            _type(root, view.auto, text, view.name)
            assert view.auto.items[0]["player_id"] == pid
            view.auto.on_down(None)
            view.auto.on_return(None)
            assert view.name.get() == "" and view.ids[-1] == pid
        assert view.chip_names() == ["● Career Guy", "■ Other Guy"]
        # 검색 결과의 '비교에 추가': 화면은 검색 그대로, 상태줄로 알린다
        app.show_search()
        app.search.nat.set("Korea, South")
        app.search.search()
        _wait(root, lambda: len(app.search.tree.get_children()) == 2)
        app.search.tree.selection_set("303")
        app.search.compare_btn.invoke()
        assert app.origin == "search" and "Never Played을(를) 비교에 추가했습니다 (3/4명)" in app.status_var.get()
        assert app.nav_items["compare"].text() == "선수 비교 (3)"
        app.show_compare()
        _wait(root, lambda: view.ready() and len(view.shown) == 3)
        root.update()
        assert not view.empty.winfo_ismapped()
        assert set(view.lines) == {301, 302, 303} and all(line in view.ax.get_lines() for line in view.lines.values())
        assert [line.get_color() for line in view.lines.values()] == list(theme.SERIES[:3])    # 칩·선·표 머리 같은 색
        assert view.summary_players() == [301, 302, 303]
        assert view.summary_cells[("league_minutes", 0)].cget("text") == "200분"
        assert view.age_tree.cget("displaycolumns") == ("age", "p0", "p1", "p2")
        ages = [view.age_tree.item(i, "values")[0] for i in view.age_tree.get_children()]
        assert ages == [f"{a}세" for a in range(23, 34)]               # 301(23, 24세) ~ 302(33세), 빈 나이도 한 줄
        first = view.age_tree.get_children()[0]
        assert view.age_tree.item(first, "values")[1:4] == ("Alpha · 120분 · 4", "", "")    # 구단은 짧은 이름
        # 하나 빼기: 나머지 색은 그대로
        view.remove(302)
        root.update()
        assert view.ids == [301, 303] and set(view.lines) == {301, 303} and view.summary_players() == [301, 303]
        assert view.lines[303].get_color() == theme.SERIES[2] and len(view.chip_names()) == 2
        # 4명까지, 다섯째는 거절, 중복은 무시
        assert view.add(310, "Extra One") == "added" and view.add(311, "Extra Two") == "added"
        assert view.slots[310] == 1                                      # 빈 색 번호를 다시 쓴다
        assert view.add(302, "Other Guy") == "full"
        root.update()
        assert view.ids == [301, 303, 310, 311] and "최대 4명" in app.status_var.get()
        assert view.note.winfo_ismapped() and "최대 4명" in view.note.cget("text")
        assert view.add(301, "Career Guy") == "duplicate" and view.ids == [301, 303, 310, 311]
        assert "이미 비교 목록에 있습니다" in app.status_var.get()
        _wait(root, lambda: view.ready() and len(view.shown) == 4)
        # 나이별 표의 열을 더블클릭하면 커리어, 돌아가기는 비교 탭으로
        root.update()
        x = view.age_tree.column("age", "width") + 20                   # 첫 선수 열 ('#2'), 테두리 몇 px 를 넘어서
        assert view.age_tree.identify_column(x) == "#2"
        assert view.on_age_double(type("Event", (), {"x": x, "y": 5})()) == "break"
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 301)
        assert app.career.back_btn.cget("text") == "선수 비교로"
        assert app.nav_items["compare"].active
        app.career.compare_btn.invoke()                                 # 커리어 화면의 '비교에 추가'도 같은 규칙
        assert "이미 비교 목록에 있습니다" in app.status_var.get() and app.origin == "compare"
        app.go_back()
        assert app.origin == "compare" and view.ids == [301, 303, 310, 311]
        assert app.nav_items["compare"].active
        # 연도 기준으로 바꿔도 선이 그대로, 점 위 hover 는 선수·날짜·나이·금액
        view.axis_buttons["date"].invoke()
        root.update()
        assert str(view.axis_buttons["date"].cget("style")) == "SegOn.TButton" and set(view.lines) == {301, 303}
        import matplotlib.dates as mdates
        from datetime import datetime
        view.last_motion = 0
        view.on_motion(_motion(view.canvas, view.ax, mdates.date2num(datetime(2025, 5, 1)), 12.0))
        assert view.hover_tip.get_visible()
        assert view.hover_tip.get_text().split("\n") == ["Career Guy", "2025-05-01 · 만 25.3세", "€12.0M"]
    finally:
        _dispose(app)


def test_sidebar_nav_switches_views_and_header(career_path, tk_root):
    from scouting.gui import logic

    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        assert [item.title for item in app.nav_items.values()] == ["선수 검색", "유망주 탐색", "선수 비교", "관심 선수"]
        assert app.current == "search" and app.nav_items["search"].active
        assert app.title_label.cget("text") == "다음 가능성을 발견하세요"
        assert app.subtitle_label.cget("text") == "데이터로 살펴보는 선수의 현재와 미래"
        for key, title in (("compare", logic.COMPARE_TITLE), ("favourites", logic.FAVOURITES_TITLE),
                           ("search", logic.SEARCH_TITLE)):
            app.nav_items[key].invoke()
            root.update()
            assert app.current == key and app.title_label.cget("text") == title
            assert [k for k, item in app.nav_items.items() if item.active] == [key]      # 활성 메뉴는 하나
        # 커리어 화면: 머리말은 선수 이름, 메뉴는 연 곳(관심 선수)이 활성
        app.show_favourites()
        app.open_career(301, origin="favourites")
        _wait(root, lambda: app.career.card is not None)
        root.update()
        assert app.current == "career" and app.title_label.cget("text") == "Career Guy"
        assert app.nav_items["favourites"].active and app.career.back_btn.cget("text") == "관심 선수로"
        app.go_back()
        assert app.current == "favourites"
    finally:
        _dispose(app)


def test_search_row_fills_detail_panel_then_opens_career(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        assert s.detail.empty.winfo_ismapped() or s.detail.card is None          # 고르기 전에는 안내만
        s.nat.set("Korea, South")
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        s.tree.selection_set("303")                                            # 첫 행(301)이 먼저 골라졌다가 303 으로
        _wait(root, lambda: s.detail.player_id == 303)
        assert s.detail.name_label.cget("text") == "Never Played" and s.detail.tiles_data is None
        s.tree.selection_set("301")
        _wait(root, lambda: s.detail.player_id == 301)
        d = s.detail
        assert not d.empty.winfo_ismapped()
        assert d.name_label.cget("text") == "Career Guy" and d.pos_label.cget("text") == "CENTRE-FORWARD"
        assert d.club_label.cget("text") == "Alpha FC  |  Korea, South"
        assert d.facts_label.cget("text").startswith("나이 ")
        # 최근 리그 시즌(2024/25): 출전 1, 득점 1, 도움 0
        assert d.season_label.cget("text") == "2024/25 시즌 · 수록 리그"
        assert [t.value.cget("text") for t in d.tiles] == ["1", "1", "0"]
        assert d.chart.labels == ["€3.0M", "€12.0M"]                           # 시장가치 추이의 값 라벨
        assert s.bars.data == {"seasons": ["23/24", "24/25"], "goals": [2, 1], "assists": [2, 0]}
        assert s.pitch.spot[0] == "ST" and s.pitch_note.cget("text") == "Centre-Forward"
        d.career_btn.invoke()                                                  # '커리어 전체 보기'
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 301)
        assert app.current == "career" and app.career.index == 0 and app.nav_items["search"].active
    finally:
        _dispose(app)


def test_star_toggle_collects_favourites_in_memory(career_path, tk_root):
    from scouting.gui import logic

    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s, fav = app.search, app.favourites_view
        app.show_favourites()
        root.update()
        _wait(root, fav.empty.winfo_ismapped)
        assert "이번 실행 동안만 유지됩니다" in fav.empty.cget("text")
        app.show_search()
        s.nat.set("Korea, South")
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        root.update()
        assert s.tree.set("301", "star") == "☆"
        x, y, w, h = s.tree.bbox("301", "star")                                # 검색 결과의 '관심' 칸을 누른다
        s.on_click(type("Click", (), {"x": x + w // 2, "y": y + h // 2})())
        assert s.tree.set("301", "star") == "★" and list(app.favourites) == [301]
        assert app.nav_items["favourites"].text() == "관심 선수 (1)"
        assert logic.FAVOURITES_NOTE in app.status_var.get()
        # 커리어 화면의 ☆ 도 같은 목록에 담는다
        app.open_career(303)
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 303)
        app.career.star_btn.invoke()
        assert list(app.favourites) == [301, 303] and s.tree.set("303", "star") == "★"
        # 관심 선수 화면: 목록, 비교에 추가, 커리어 열기, 해제
        app.nav_items["favourites"].invoke()
        root.update()
        assert not fav.empty.winfo_ismapped() and fav.count.cget("text") == "2명"
        assert fav.tree.get_children() == ("301", "303")
        assert fav.tree.item("303", "values")[0] == "Never Played"
        fav.tree.selection_set("303")
        fav.compare_btn.invoke()
        assert "Never Played을(를) 비교에 추가했습니다" in app.status_var.get() and app.compare.ids == [303]
        fav.tree.see("301")
        root.update()
        x, y, w, h = fav.tree.bbox("301", "name")
        fav.tree.selection_set("301")
        fav.on_double(type("Event", (), {"x": x + w // 2, "y": y + h // 2})())
        _wait(root, lambda: app.career.card is not None and app.career.card["player_id"] == 301)
        assert app.origin == "favourites" and app.career.back_btn.cget("text") == "관심 선수로"
        app.go_back()
        fav.tree.selection_set("303")
        fav.remove_btn.invoke()                                                 # 관심 해제
        assert list(app.favourites) == [301] and fav.tree.get_children() == ("301",)
        assert s.tree.set("303", "star") == "☆"
        _wait(root, lambda: s.detail.player_id == 301)                          # 검색의 첫 행(301) 프로필
        s.detail.star_btn.invoke()                                              # 프로필 카드의 ★ 로도 해제
        root.update()
        assert not app.favourites
        _wait(root, fav.empty.winfo_ismapped)
        assert app.nav_items["favourites"].text() == "관심 선수"
    finally:
        _dispose(app)


def test_u23_chip_sets_age_filter(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        assert s.chips["age"].cget("text") == "나이 전체"
        s.u23_chip.invoke()
        assert s.u23.get() and s.max_age.get() == "23" and s.chips["age"].cget("text") == "나이 범위"
        assert s.u23_chip.instate(["selected"]) and not s.chips["age"].instate(["selected"])
        s.search()
        _wait(root, lambda: s.last_filters is not None and not s.pending)
        assert s.last_filters["max_age"] == 23
        assert set(s.tree.get_children()) == {"303"}                           # 2004년생만
        s.u23_chip.invoke()
        assert not s.u23.get() and s.max_age.get() == ""
        s.max_age.set("23")                                                     # 나이 칸에 23을 직접 써도 칩이 켜진다
        assert s.u23.get()
        s.reset()
        assert not s.u23.get() and s.chips["age"].cget("text") == "나이 전체"
    finally:
        _dispose(app)


def _box(widget):
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    return x, y, x + widget.winfo_width(), y + widget.winfo_height()


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_sidebar_collapse_gives_main_area_the_width(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        root.update()
        side_w, stage_w = app.side.winfo_width(), app.stage.winfo_width()
        tree_w = app.search.tree.winfo_width()
        app.sidebar_btn.invoke()                                            # 접기 (Ctrl+B 와 같다)
        root.update()
        assert app.sidebar_collapsed and app.side.winfo_width() < side_w / 2
        assert app.stage.winfo_width() > stage_w + (side_w - app.side.winfo_width()) * 0.9   # 늘어난 폭을 본문이 쓴다
        assert app.search.tree.winfo_width() > tree_w                       # 표도 다시 배치된다
        item = app.nav_items["search"]
        assert item.compact and item.cget("text") == "" and item.active and item.text() == "선수 검색"
        assert not app.brand_text.winfo_ismapped()
        app.nav_items["compare"].invoke()                                   # 접힌 채로 화면을 바꿔도 그대로
        root.update()
        assert app.sidebar_collapsed and app.nav_items["compare"].active
        app.toggle_sidebar()
        root.update()
        assert not app.sidebar_collapsed and app.side.winfo_width() == side_w
        assert app.nav_items["search"].cget("text").strip() == "선수 검색" and app.brand_text.winfo_ismapped()
    finally:
        _dispose(app)


def test_filters_fold_away_and_show_a_summary(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        root.update()
        assert not s.filters_open and not s.chip_row.winfo_ismapped() and not s.summary.winfo_ismapped()
        results_h = s.tree.winfo_height()
        s.filter_btn.invoke()                                               # '필터' 토글: 칩 줄이 펼쳐진다
        root.update()
        assert s.filters_open and s.chip_row.winfo_ismapped() and s.filter_btn.instate(["selected"])
        assert s.tree.winfo_height() < results_h                           # 칩 줄이 펴지면 목록 카드가 그만큼 낮아진다
        s.chips["league"].invoke()
        s.league.set("Premier League (England)")
        s.on_league()
        s.club_pick.set("Alpha FC")
        s.refresh_club_note()
        root.update()
        assert s.panel.winfo_ismapped() and s.panel_close.winfo_ismapped()
        s.filter_btn.invoke()                                               # 접으면 칩 줄과 패널이 함께 사라지고 요약만
        root.update()
        assert not s.chip_row.winfo_ismapped() and not s.panel.winfo_ismapped() and s.open_panel is None
        assert s.summary.winfo_ismapped() and s.summary_label.cget("text") == "필터: Alpha FC"
        s.u23_chip.invoke()
        assert s.summary_label.cget("text") == "필터: Alpha FC · 23세 이하"
        s.summary_reset.invoke()                                            # ✕ 초기화
        root.update()
        assert not s.summary.winfo_ismapped() and s.club_pick.get() == "리그 전체"
        assert abs(s.tree.winfo_height() - results_h) <= 2                 # 목록 카드가 빈 높이를 다시 쓴다
        s.chips["nat"].invoke()                                             # 칩이 접혀 있어도 패널을 열면 칩 줄이 펴진다
        assert s.filters_open and s.open_panel == "nat"
    finally:
        _dispose(app)


def test_league_panel_fields_never_clip_or_overlap(career_path, tk_root):
    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        s = app.search
        scale = app.dpi / 96.0
        s.chips["league"].invoke()
        for width, height in ((1440, 900), (1100, 700)):                  # 기본 크기와 최소 크기(논리 px)
            for collapsed in (False, True):
                app.set_sidebar(collapsed)
                root.geometry(f"{round(width * scale)}x{round(height * scale)}")
                for _ in range(5):
                    root.update()
                panel = _box(s.panel)
                groups = [w.master for w in (s.league_box, s.club_box, s.club_field)]
                boxes = [_box(g) for g in groups] + [_box(s.panel_close), _box(s.club_note)]
                for box in boxes:                                           # 패널 안에 다 들어간다
                    assert panel[0] <= box[0] and box[2] <= panel[2] and panel[1] <= box[1] and box[3] <= panel[3], \
                        (width, collapsed, box, panel)
                for i, a in enumerate(boxes):                               # 서로 겹치지 않는다
                    for b in boxes[i + 1:]:
                        assert not _overlap(a, b), (width, collapsed, a, b)
                for g in groups:                                            # 라벨도 잘리지 않는다
                    label = g.winfo_children()[0]
                    assert label.winfo_width() >= label.winfo_reqwidth()
                # 낮은 창에서 패널이 열려도 선수 목록은 사라지지 않는다 (아래 두 카드를 먼저 접는다)
                assert s.tree.winfo_ismapped() and s.tree.winfo_height() >= 120 * scale, (width, collapsed)
    finally:
        _dispose(app)


def test_no_initials_avatars_anywhere(career_path, tk_root):
    from scouting.gui import components, logic

    root = tk_root
    _show(root)
    app = ScoutingApp(root, career_path)
    try:
        assert not hasattr(components, "Avatar") and not hasattr(logic, "initials")
        s = app.search
        s.nat.set("Korea, South")
        s.search()
        _wait(root, lambda: len(s.tree.get_children()) == 2)
        assert [str(v) for v in s.tree.cget("show")] == ["headings"]           # 아바타용 #0 열이 없다
        assert all(not s.tree.item(i, "image") for i in s.tree.get_children())
        _wait(root, lambda: s.detail.player_id == 301)
        assert not hasattr(s.detail, "avatar") and not hasattr(app.career, "avatar")
        app.toggle_favourite(s.rows[301])
        assert [str(v) for v in app.favourites_view.tree.cget("show")] == ["headings"]
    finally:
        _dispose(app)
