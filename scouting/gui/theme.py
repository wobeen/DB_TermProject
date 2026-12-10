"""Design tokens, font resolution and ttk/matplotlib styling for the scouting GUI.

"SCOUT NOTE" light dashboard: very light grey page, white rounded cards with a thin border, one primary blue for
actions, active text and numbers, a light-blue fill for the active/selected state. Red is used only for errors.
Views never hardcode colours; every colour lives here as a named token.
"""

from __future__ import annotations

from dataclasses import dataclass

# --- palette ------------------------------------------------------------------------------------------
PRIMARY = "#1A56DB"           # 단추, 활성 글씨, 숫자
PRIMARY_HOVER = "#1747B8"     # 주 단추 hover
PRIMARY_PRESSED = "#123A96"
PRIMARY_FILL = "#E8F0FE"      # 활성 메뉴, 선택 행
PRIMARY_FILL_HOVER = "#DCE7FD"
SECONDARY = "#9EC5FE"         # 막대 차트의 두 번째 계열(도움), 커리어 띠의 번갈아 쓰는 블록
INK = "#0F172A"
MUTED = "#64748B"
SUBTLE = "#94A3B8"            # 비활성 글씨, 아이콘 외곽
BORDER = "#E2E8F0"
BORDER_STRONG = "#CBD5E1"     # 입력 칸 테두리, 스크롤 막대
PAGE = "#F5F7FA"
CARD = "#FFFFFF"
HOVER = "#F1F5F9"             # 표 머리 행, 고스트 단추 hover
ERROR = "#DC2626"
ERROR_FILL = "#FEF2F2"
WHITE = "#FFFFFF"


def mix(hex_color: str, with_color: str = WHITE, amount: float = 0.55) -> str:
    """hex_color 를 with_color 쪽으로 amount 만큼 섞는다 (amount=0.55 -> 원색 45% 틴트)."""
    a = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(with_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(a, b))


ZEBRA = "#F8FAFC"                         # 흰 표 위의 아주 옅은 줄무늬
PRIMARY_AREA = mix(PRIMARY, WHITE, 0.9)   # 시장가치 선 아래 면
YOUTH = "#CBD5E1"                         # 커리어 띠의 유스 블록 (INK 글씨)
STRIP = (PRIMARY, SECONDARY, YOUTH)       # 커리어 띠 블록 색 (번갈아 0/1, 유스 2)
STRIP_TEXT = (WHITE, INK, INK)            # 블록 안 구단 이름 글씨 (대비 4.5:1 이상)
FEE_MARK = INK                            # 이적료가 있는 이적 표시

# 아바타(이니셜 원) 색. 흰 글씨와의 대비가 모두 4.5:1 이상인 중간 톤. 이름 해시로 고른다 (logic.avatar_index).
AVATAR = ("#1A56DB", "#0E7490", "#6D28D9", "#B45309", "#047857", "#BE185D", "#4338CA", "#475569")

# 선수 비교 시리즈 4색 (칩·선·표 머리 표시에 같은 색). 주색 파랑을 앞세우고, 두 명 비교에서 가장 멀리 떨어지는 호박색,
# 하늘색, INK 를 더했다. 적록·청황 색각 이상 시뮬레이션(Machado 2009, 강도 1.0)에서 어느 두 색도 CIELAB ΔE 27 이상
# 떨어진다(정상 시각 57). 색만으로 구분하지 않도록 시리즈마다 점 모양(SERIES_MARKERS, 글자 SERIES_GLYPHS)도 다르게 쓴다.
SERIES = (PRIMARY, "#B45309", "#0EA5E9", INK)
SERIES_TEXT = (WHITE, WHITE, INK, WHITE)     # 칩 위 글씨 (대비 4.5:1 이상)
SERIES_MARKERS = ("o", "s", "^", "D")
SERIES_GLYPHS = ("●", "■", "▲", "◆")
BEST_TINT = PRIMARY_FILL                     # 비교 표에서 가장 큰 값 칸의 옅은 바탕 (글씨는 PRIMARY 굵게)

# --- fonts --------------------------------------------------------------------------------------------
KO_ORDER = ("Noto Sans KR", "맑은 고딕", "Malgun Gothic", "Segoe UI")
NUM_ORDER = ("Segoe UI", "Bahnschrift")

# 포인트. title: 화면 제목, card: 카드 제목, stat: 숫자 타일, name: 상세 패널의 선수 이름
SIZES = {"title": 24, "subtitle": 11, "name": 20, "card": 13, "section": 13, "body": 10, "label": 9,
         "stat": 22, "big": 16, "nav": 11, "brand": 17}


def _first(available, order, default):
    for family in order:
        if family in available:
            return family
    return default


@dataclass(frozen=True)
class Fonts:
    ko: str
    ko_semibold: str | None        # 별도 패밀리로 존재할 때만 (예: "Noto Sans KR Medium")
    num: str

    def spec(self, kind: str) -> tuple:
        size = SIZES[kind]
        if kind in ("title", "name", "card", "section"):
            return (self.ko, size, "bold")
        if kind == "stat":
            return (self.num, size, "bold")
        if kind == "big":
            return (self.num, size, "bold")
        if kind == "brand":
            return (self.num, size, "bold")
        return (self.ko, size)

    def semibold(self, size: float = SIZES["body"]) -> tuple:
        return (self.ko_semibold, size) if self.ko_semibold else (self.ko, size, "bold")

    def summary(self) -> dict:
        return {"ko": self.ko, "ko_semibold": self.ko_semibold, "num": self.num}


def resolve_fonts(root) -> Fonts:
    """tkinter 에 실제로 설치된 패밀리에서 폴백 순서대로 고른다."""
    import tkinter.font as tkfont

    available = set(tkfont.families(root))
    ko = _first(available, KO_ORDER, "TkDefaultFont")
    medium = f"{ko} Medium"
    return Fonts(ko=ko, ko_semibold=medium if medium in available else None, num=_first(available, NUM_ORDER, ko))


def configure_matplotlib(fonts: Fonts) -> dict:
    """matplotlib 도 같은 폴백 순서를 쓴다. 숫자/라틴은 Segoe UI, 한글은 Noto Sans KR / 맑은 고딕으로 글리프 단위 폴백."""
    from matplotlib import font_manager, rcParams

    names = {f.name for f in font_manager.fontManager.ttflist}
    ko = _first(names, ("Noto Sans KR", "Malgun Gothic", "Segoe UI"), "DejaVu Sans")
    num = _first(names, ("Segoe UI", ko), ko)
    rcParams["font.family"] = [num, ko, "DejaVu Sans"] if num != ko else [ko, "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False
    return {"ko": ko, "num": num}


def style_axes(ax, scale: float = 1.0, *, grid: bool = True) -> None:
    """모든 차트가 쓰는 공통 스타일: 흰 바탕, 위/오른쪽 선 없음, y 격자만 BORDER, 눈금은 MUTED."""
    ax.set_facecolor(CARD)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(BORDER_STRONG)
    ax.tick_params(colors=MUTED, labelsize=9 * scale, length=0, pad=4 * scale)
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)
    if grid:
        ax.grid(axis="y", color=BORDER, linewidth=0.8)
        ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)


def configure_ttk(style, fonts: Fonts, display_scale: float, tree_linespace: int) -> None:
    """clam 기반 색·글꼴. 둥근 단추·칩·카드·입력 칸의 그림 요소는 components.install_styles 가 만든다."""
    style.theme_use("clam")
    s = display_scale
    body, label = fonts.spec("body"), fonts.spec("label")
    pad = max(3, round(2 * s))
    style.configure(".", background=PAGE, foreground=INK, font=body, bordercolor=BORDER,
                    lightcolor=PAGE, darkcolor=PAGE, troughcolor=PAGE, focuscolor=PRIMARY,
                    selectbackground=PRIMARY_FILL, selectforeground=INK)
    style.configure("TFrame", background=PAGE)
    style.configure("Surface.TFrame", background=CARD)
    style.configure("Side.TFrame", background=CARD)
    style.configure("Rule.TFrame", background=BORDER)
    style.configure("TLabel", background=PAGE, foreground=INK, font=body)
    style.configure("Muted.TLabel", foreground=MUTED, font=label)
    style.configure("Title.TLabel", font=fonts.spec("title"))
    style.configure("Subtitle.TLabel", foreground=MUTED, font=fonts.spec("subtitle"))
    style.configure("Error.TLabel", foreground=ERROR)
    # 카드(흰 바탕) 위의 글
    style.configure("Card.TLabel", background=CARD, foreground=INK, font=body)
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=label)
    style.configure("CardBodyMuted.TLabel", background=CARD, foreground=MUTED, font=body)
    style.configure("CardTitle.TLabel", background=CARD, foreground=INK, font=fonts.spec("card"))
    style.configure("CardCount.TLabel", background=CARD, foreground=MUTED, font=fonts.spec("subtitle"))
    style.configure("CardStrong.TLabel", background=CARD, foreground=INK, font=fonts.semibold(10))
    style.configure("CardError.TLabel", background=CARD, foreground=ERROR, font=label)
    style.configure("Section.TLabel", background=CARD, foreground=INK, font=fonts.spec("card"))
    style.configure("Name.TLabel", background=CARD, foreground=INK, font=fonts.spec("name"))
    style.configure("PosCaps.TLabel", background=CARD, foreground=PRIMARY, font=(fonts.num, 11, "bold"))
    style.configure("Big.TLabel", background=CARD, foreground=PRIMARY, font=fonts.spec("big"))
    style.configure("Stat.TLabel", background=CARD, foreground=PRIMARY, font=fonts.spec("stat"))
    style.configure("StatLabel.TLabel", background=CARD, foreground=INK, font=fonts.semibold(10))
    style.configure("Pill.TLabel", background=PRIMARY_FILL, foreground=PRIMARY, font=fonts.semibold(10),
                    padding=(round(10 * s), round(2 * s)))
    style.configure("Empty.TLabel", background=CARD, foreground=MUTED, font=body)
    style.configure("Status.TLabel", background=PAGE, foreground=MUTED, font=label)
    # 사이드바
    style.configure("Brand.TLabel", background=CARD, foreground=PRIMARY, font=fonts.spec("brand"))
    style.configure("BrandSub.TLabel", background=CARD, foreground=MUTED, font=(fonts.ko, 8))

    arrow = round(12 * s)        # clam 은 arrowsize 를 DPI 에 맞춰 키워 주지 않는다
    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=CARD, background=CARD, foreground=INK, bordercolor=BORDER_STRONG,
                        lightcolor=CARD, darkcolor=CARD, insertcolor=INK, arrowcolor=MUTED,
                        padding=(round(6 * s), round(4 * s)), arrowsize=arrow)
        style.map(name, bordercolor=[("focus", PRIMARY)], lightcolor=[("focus", PRIMARY)],
                  darkcolor=[("focus", PRIMARY)], fieldbackground=[("readonly", CARD), ("disabled", HOVER)],
                  foreground=[("readonly", INK), ("disabled", SUBTLE)], selectbackground=[("readonly", CARD)],
                  selectforeground=[("readonly", INK)], background=[("readonly", CARD)])
    # 둥근 입력 칸 안의 테두리 없는 Entry
    style.configure("Bare.TEntry", fieldbackground=CARD, background=CARD, bordercolor=CARD, lightcolor=CARD,
                    darkcolor=CARD, padding=(0, round(2 * s)))
    style.map("Bare.TEntry", bordercolor=[("focus", CARD)], lightcolor=[("focus", CARD)],
              darkcolor=[("focus", CARD)])
    style.configure("TRadiobutton", background=CARD, foreground=INK, indicatorcolor=CARD, focuscolor=PRIMARY)
    style.map("TRadiobutton", indicatorcolor=[("selected", PRIMARY)], background=[("active", CARD)])
    # 화살표 없는 얇은 스크롤 막대
    for orient in ("Vertical", "Horizontal"):
        style.layout(f"{orient}.TScrollbar", [(f"{orient}.Scrollbar.trough", {"sticky": "nswe", "children": [
            (f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("TScrollbar", background=BORDER, troughcolor=CARD, bordercolor=CARD,
                    lightcolor=BORDER, darkcolor=BORDER, gripcount=0, width=round(8 * s),
                    arrowsize=round(9 * s))
    style.map("TScrollbar", background=[("active", SUBTLE)], lightcolor=[("active", SUBTLE)],
              darkcolor=[("active", SUBTLE)])

    tree_kw = dict(background=CARD, fieldbackground=CARD, foreground=INK, bordercolor=CARD, lightcolor=CARD,
                   darkcolor=CARD, rowheight=tree_linespace + pad * 3, font=body, borderwidth=0)
    selected = dict(background=[("selected", PRIMARY_FILL)], foreground=[("selected", INK)])
    style.configure("Treeview", **tree_kw)
    style.map("Treeview", **selected)
    # 검색·관심 선수 표: 아바타 그림이 들어가는 높은 행
    style.configure("Players.Treeview", **{**tree_kw, "rowheight": round(max(tree_linespace * 2.1, 38 * s))})
    style.map("Players.Treeview", **selected)
    style.configure("Season.Treeview", **{**tree_kw, "rowheight": round(tree_linespace * 1.5)})
    style.map("Season.Treeview", **selected)
    # 기본 펼침 화살표는 작아서 빼고, 시즌 칸의 ＋/－ 글자가 그 역할을 한다 (행 어디를 눌러도 토글).
    style.layout("Season.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}),
        ("Treeitem.focus", {"side": "left", "sticky": "", "children": [
            ("Treeitem.text", {"side": "left", "sticky": ""})]})]})])
    # 선수 비교의 나이별 표: 열 머리의 시리즈 표시(그림)를 이름 왼쪽에 둔다 (기본 Treeheading 은 그림이 오른쪽).
    style.configure("Compare.Treeview", **tree_kw)
    style.map("Compare.Treeview", **selected)
    style.layout("Compare.Treeview.Heading", [("Treeheading.cell", {"sticky": "nswe"}), ("Treeheading.border", {
        "sticky": "nswe", "children": [("Treeheading.padding", {"sticky": "nswe", "children": [
            ("Treeheading.image", {"side": "left", "sticky": ""}),
            ("Treeheading.text", {"sticky": "we"})]})]})])
    style.configure("Treeview.Heading", background=HOVER, foreground=MUTED, relief="flat", borderwidth=0,
                    font=fonts.semibold(9), padding=(round(6 * s), round(5 * s)), lightcolor=HOVER,
                    darkcolor=HOVER, bordercolor=HOVER)
    style.map("Treeview.Heading", background=[("active", HOVER)], relief=[("pressed", "flat")])
