"""SCOUT NOTE component set: rounded cards, buttons, chips, search field, nav items, stat tiles, tooltips.

Tkinter has no border-radius. Every rounded shape here is a small anti-aliased image (drawn 4x with Pillow and
downsampled) used as a ttk 9-slice image element (`element_create(..., "image", border=r)`): ttk stretches the
edges and keeps the corners, so cards and buttons resize natively without redraw or flicker, and hover, pressed,
selected, focus and disabled states come from ttk state maps. The stretched images are opaque, with the surface
they sit on (page or card) painted outside the corners, because Tk alpha-blends translucent photos pixel by pixel
and that made a full-window redraw take seconds. Hence every shape has a page and a card variant.

Small icons are RGBA; Tk blends their alpha over whatever they sit on.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from . import theme

SS = 4                    # 그림을 4배로 그린 뒤 줄여 가장자리를 부드럽게 한다
_TRANSPARENT = (0, 0, 0, 0)


def scale_of(widget) -> float:
    try:
        return float(widget.winfo_fpixels("1i")) / 96.0
    except tk.TclError:
        return 1.0


def _rgba(color: str, alpha: int = 255) -> tuple:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16), alpha


def _bank(widget) -> dict:
    """루트 창마다 하나: 만든 PhotoImage 를 붙잡아 둔다 (참조가 사라지면 Tk 가 그림을 지운다)."""
    root = widget._root()
    bank = getattr(root, "_scout_images", None)
    if bank is None:
        bank = {}
        root._scout_images = bank
    return bank


def _photo(widget, key, render) -> ImageTk.PhotoImage:
    bank = _bank(widget)
    if key not in bank:
        bank[key] = ImageTk.PhotoImage(render(), master=widget._root())
    return bank[key]


# --- 그림 ------------------------------------------------------------------------------------------
def render_box(w: int, h: int, radius: float, fill: str | None, outline: str | None = None,
               width: float = 1.0, bg: str | None = None) -> Image.Image:
    """둥근 사각형. fill=None 이면 속이 비고(bg 또는 투명), outline=None 이면 테두리가 없다.

    bg 를 주면 모서리 바깥을 그 색으로 칠한 불투명 RGB 그림을 돌려준다. Tk 는 반투명 그림을 화소마다 섞어 그려서
    큰 카드·단추를 바둑판처럼 이어 그릴 때 매우 느리므로, 늘어나는 9-slice 그림은 모두 불투명으로 만든다.
    """
    W, H = w * SS, h * SS
    image = Image.new("RGB", (W, H), bg) if bg else Image.new("RGBA", (W, H), _TRANSPARENT)
    draw = ImageDraw.Draw(image)
    inside = _rgba(fill) if fill else (_rgba(bg) if bg else _TRANSPARENT)
    r = radius * SS
    if outline:
        draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=_rgba(outline))
        inset = max(1, round(width * SS))
        draw.rounded_rectangle([inset, inset, W - 1 - inset, H - 1 - inset], radius=max(0, r - inset), fill=inside)
    elif fill:
        draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=inside)
    return image.resize((w, h), Image.LANCZOS)


def _star_points(cx, cy, outer, inner):
    import math

    points = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = math.radians(-90 + i * 36)
        points.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return points


def render_icon(name: str, size: int, color: str) -> Image.Image:
    """선 아이콘 (투명 바탕). 이름: search, bars, swap, star, star_fill, chevron, chevron_left, chevron_right,
    refresh, db, check, ball."""
    import math

    S = size * SS
    image = Image.new("RGBA", (S, S), _TRANSPARENT)
    d = ImageDraw.Draw(image)
    c = _rgba(color)
    w = max(SS, round(S * 0.095))

    def P(x, y):
        return x * S, y * S

    def dot(x, y, r):
        d.ellipse([x * S - r, y * S - r, x * S + r, y * S + r], fill=c)

    if name == "search":
        d.ellipse([*P(0.12, 0.12), *P(0.68, 0.68)], outline=c, width=w)
        d.line([P(0.62, 0.62), P(0.88, 0.88)], fill=c, width=round(w * 1.15))
        dot(0.88, 0.88, w * 0.57)
    elif name == "bars":
        for x, top in ((0.14, 0.52), (0.42, 0.3), (0.7, 0.1)):
            d.rounded_rectangle([*P(x, top), *P(x + 0.17, 0.9)], radius=S * 0.03, fill=c)
    elif name == "swap":
        d.line([P(0.12, 0.33), P(0.84, 0.33)], fill=c, width=w)
        d.line([P(0.64, 0.14), P(0.86, 0.33), P(0.64, 0.52)], fill=c, width=w, joint="curve")
        d.line([P(0.16, 0.69), P(0.88, 0.69)], fill=c, width=w)
        d.line([P(0.36, 0.5), P(0.14, 0.69), P(0.36, 0.88)], fill=c, width=w, joint="curve")
    elif name in ("star", "star_fill"):
        points = _star_points(S / 2, S * 0.53, S * 0.44, S * 0.19)
        if name == "star_fill":
            d.polygon(points, fill=c)
        else:
            d.line(points + points[:2], fill=c, width=round(w * 0.85), joint="curve")
    elif name in ("chevron", "chevron_up", "chevron_left", "chevron_right"):
        shape = {"chevron": [(0.25, 0.38), (0.5, 0.63), (0.75, 0.38)],
                 "chevron_up": [(0.25, 0.62), (0.5, 0.37), (0.75, 0.62)],
                 "chevron_left": [(0.6, 0.22), (0.35, 0.5), (0.6, 0.78)],
                 "chevron_right": [(0.4, 0.22), (0.65, 0.5), (0.4, 0.78)]}[name]
        d.line([P(*p) for p in shape], fill=c, width=w, joint="curve")
    elif name == "refresh":
        d.arc([*P(0.14, 0.14), *P(0.86, 0.86)], start=-30, end=260, fill=c, width=w)
        tip = (0.5 + 0.36 * math.cos(math.radians(-30)), 0.5 + 0.36 * math.sin(math.radians(-30)))
        d.polygon([P(tip[0] + 0.15, tip[1] - 0.17), P(tip[0] + 0.13, tip[1] + 0.12), P(tip[0] - 0.14, tip[1] - 0.04)],
                  fill=c)
    elif name == "db":
        d.ellipse([*P(0.16, 0.08), *P(0.84, 0.32)], outline=c, width=w)
        d.line([P(0.16, 0.2), P(0.16, 0.8)], fill=c, width=w)
        d.line([P(0.84, 0.2), P(0.84, 0.8)], fill=c, width=w)
        d.arc([*P(0.16, 0.38), *P(0.84, 0.62)], start=0, end=180, fill=c, width=w)
        d.arc([*P(0.16, 0.68), *P(0.84, 0.92)], start=0, end=180, fill=c, width=w)
    elif name == "menu":
        for y in (0.25, 0.5, 0.75):
            d.line([P(0.16, y), P(0.84, y)], fill=c, width=w)
    elif name == "check":
        d.line([P(0.2, 0.52), P(0.42, 0.74), P(0.8, 0.3)], fill=c, width=round(w * 1.3), joint="curve")
    elif name == "ball":
        # 흰 공 + 파란 테두리, 가운데 파란 오각형과 이음선, 가장자리에 반쯤 보이는 오각형 다섯 개
        d.ellipse([0, 0, S - 1, S - 1], fill=_rgba(theme.WHITE))
        cx = cy = S / 2
        inner = [(cx + S * 0.15 * math.cos(math.radians(-90 + i * 72)),
                  cy + S * 0.15 * math.sin(math.radians(-90 + i * 72))) for i in range(5)]
        d.polygon(inner, fill=c)
        for i, (x, y) in enumerate(inner):
            a = math.radians(-90 + i * 72)                     # 가운데 오각형 꼭짓점 방향
            d.line([(x, y), (cx + S * 0.34 * math.cos(a), cy + S * 0.34 * math.sin(a))], fill=c,
                   width=round(S * 0.045))
            px, py = cx + S * 0.5 * math.cos(a), cy + S * 0.5 * math.sin(a)      # 그 바깥 가장자리 오각형
            patch = [(px + S * 0.17 * math.cos(a + math.pi + math.radians(j * 72)),
                      py + S * 0.17 * math.sin(a + math.pi + math.radians(j * 72))) for j in range(5)]
            d.polygon(patch, fill=c)
        mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, S - 1, S - 1], fill=255)
        clipped = Image.new("RGBA", (S, S), _TRANSPARENT)
        clipped.paste(image, (0, 0), mask)
        ImageDraw.Draw(clipped).ellipse([0, 0, S - 1, S - 1], outline=c, width=round(S * 0.075))
        image = clipped
    else:
        raise ValueError(f"unknown icon {name!r}")
    return image.resize((size, size), Image.LANCZOS)


def icon(widget, name: str, size: float, color: str) -> ImageTk.PhotoImage:
    """논리 px 크기의 아이콘 (화면 배율을 곱한다)."""
    px = max(8, round(size * scale_of(widget)))
    return _photo(widget, ("icon", name, px, color), lambda: render_icon(name, px, color))


# --- ttk 스타일 ------------------------------------------------------------------------------------
# 단추 종류: 바탕·테두리·글씨와 상태별 바탕. None = 투명(스타일 배경이 비친다).
_BUTTONS = {
    "Primary": dict(fill=theme.PRIMARY, text=theme.WHITE, hover=theme.PRIMARY_HOVER, pressed=theme.PRIMARY_PRESSED,
                    disabled=theme.mix(theme.PRIMARY, theme.WHITE, 0.55), disabled_text=theme.WHITE, radius=8,
                    pad=(18, 7), weight="semibold", size=11),
    "Secondary": dict(fill=theme.CARD, outline=theme.BORDER_STRONG, text=theme.INK, hover=theme.HOVER,
                      pressed=theme.BORDER, disabled_text=theme.SUBTLE, radius=8, pad=(14, 6), weight="semibold"),
    "Ghost": dict(fill=None, text=theme.INK, hover=theme.HOVER, pressed=theme.BORDER, disabled_text=theme.SUBTLE,
                  radius=8, pad=(8, 5)),
    "Link": dict(fill=None, text=theme.PRIMARY, hover=None, hover_text=theme.PRIMARY_PRESSED,
                 disabled_text=theme.SUBTLE, radius=6, pad=(4, 4), weight="semibold"),
    "Chip": dict(fill=theme.CARD, outline=theme.BORDER_STRONG, text=theme.INK, hover=theme.HOVER,
                 pressed=theme.BORDER, selected=theme.PRIMARY_FILL, selected_outline=theme.PRIMARY,
                 selected_text=theme.PRIMARY, radius=10, pad=(14, 7), weight="semibold"),
    "SegOn": dict(fill=theme.PRIMARY_FILL, outline=theme.PRIMARY, text=theme.PRIMARY, hover=theme.PRIMARY_FILL_HOVER,
                  pressed=theme.PRIMARY_FILL_HOVER, radius=8, pad=(12, 5), weight="semibold"),
    "SegOff": dict(fill=theme.CARD, outline=theme.BORDER, text=theme.MUTED, hover=theme.HOVER, hover_text=theme.INK,
                   pressed=theme.BORDER, radius=8, pad=(12, 5)),
    "Nav": dict(fill=None, text=theme.INK, hover=theme.HOVER, pressed=theme.HOVER, selected=theme.PRIMARY_FILL,
                selected_hover=theme.PRIMARY_FILL_HOVER, selected_text=theme.PRIMARY, radius=10, pad=(14, 10),
                weight="semibold", size=11, anchor="w"),
}
# 바탕별 변형: 카드(흰 바탕)는 '<종류>.TButton', 페이지(옅은 회색)는 '<종류>.Page.TButton'
SURFACES = {theme.CARD: "", theme.PAGE: ".Page"}


def button_style(kind: str, on: str = theme.CARD) -> str:
    return f"{kind}{SURFACES[on]}.TButton"


def _element(style, name, images, **kw):
    if name not in style.element_names():
        style.element_create(name, "image", images[0], *images[1:], sticky="nsew", padding=0, width=0, height=0,
                             **kw)


def install_styles(root, fonts, scale: float) -> None:
    """둥근 단추·칩·체크 칩·카드·입력 칸·배지의 그림 요소와 레이아웃. 같은 Tk 안에서 다시 불러도 된다."""
    style = ttk.Style(root)
    s = scale

    def box(w, h, r, fill, outline, width, bg):
        return _photo(root, ("box", w, h, r, fill, outline, width, bg),
                      lambda: render_box(w, h, r, fill, outline, width, bg))

    line = max(1.0, s)

    def shape(r, fill, outline=None, width=line, *, bg):
        """9-slice 원본: 모서리 r 과 넉넉한 가운데(128px). 가운데가 좁으면 ttk 가 수천 번 이어 붙여 그린다."""
        side = 2 * r + 128
        return box(side, side, r, fill, outline, width, bg)

    focus_width = max(1.5, 1.5 * s)
    for kind, spec in _BUTTONS.items():
        r = round(spec["radius"] * s)
        fill, outline = spec["fill"], spec.get("outline")
        font = fonts.semibold(spec.get("size", 10)) if spec.get("weight") else (fonts.ko, spec.get("size", 10))
        foreground = [("disabled", spec.get("disabled_text", spec["text"]))]
        if spec.get("selected_text"):
            foreground.append(("selected", spec["selected_text"]))
        if spec.get("hover_text"):
            foreground.append(("active", spec["hover_text"]))
        for on, suffix in SURFACES.items():
            name = f"{kind}{suffix}.TButton"
            images = [shape(r, fill, outline, bg=on),
                      ("disabled", shape(r, spec.get("disabled", fill), theme.BORDER if outline else None, bg=on))]
            if spec.get("pressed"):
                images.append(("pressed", shape(r, spec["pressed"], outline, bg=on)))
            if spec.get("selected"):
                sel_outline = spec.get("selected_outline")
                images.append(("selected", "active",
                               shape(r, spec.get("selected_hover", spec["selected"]), sel_outline, bg=on)))
                images.append(("selected", shape(r, spec["selected"], sel_outline, bg=on)))
            if spec.get("hover"):
                images.append(("active", shape(r, spec["hover"], outline, bg=on)))
            images.append(("focus", shape(r, fill, theme.PRIMARY, focus_width, bg=on)))
            element = f"{kind}{suffix}.rbox"
            _element(style, element, images, border=r + 1)
            style.layout(name, [(element, {"sticky": "nswe", "children": [("Button.padding", {
                "sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
            style.configure(name, background=on, foreground=spec["text"], font=font, relief="flat",
                            padding=(round(spec["pad"][0] * s), round(spec["pad"][1] * s)),
                            anchor=spec.get("anchor", "center"), focuscolor=on)
            style.map(name, foreground=foreground, background=[("active", on), ("pressed", on), ("disabled", on)])

    # 체크 칩 ('23세 이하'): 칩 모양 + 둥근 체크 상자
    r = round(10 * s)
    _element(style, "CheckChip.rbox", [shape(r, theme.CARD, theme.BORDER_STRONG, bg=theme.PAGE),
                                       ("selected", shape(r, theme.PRIMARY_FILL, theme.PRIMARY, bg=theme.PAGE)),
                                       ("active", shape(r, theme.CARD, theme.SUBTLE, bg=theme.PAGE)),
                                       ("focus", shape(r, theme.CARD, theme.PRIMARY, focus_width, bg=theme.PAGE))],
             border=r + 1)
    box_px = round(16 * s)
    gap = round(8 * s)

    def check_image(on: bool):
        under = theme.PRIMARY_FILL if on else theme.CARD          # 칩 바탕 (선택되면 옅은 파랑)

        def render():
            image = Image.new("RGB", (box_px + gap, box_px), under)
            square = render_box(box_px, box_px, max(2, round(4 * s)), theme.PRIMARY if on else theme.CARD,
                                None if on else theme.BORDER_STRONG, max(1.0, 1.2 * s), bg=under)
            image.paste(square, (0, 0))
            if on:
                mark = render_icon("check", box_px, theme.WHITE)
                image.paste(mark, (0, 0), mark)
            return image
        return _photo(root, ("checkbox", on, box_px, gap), render)

    if "CheckChip.indicator" not in style.element_names():
        style.element_create("CheckChip.indicator", "image", check_image(False), ("selected", check_image(True)),
                             sticky="")
    style.layout("CheckChip.TCheckbutton", [("CheckChip.rbox", {"sticky": "nswe", "children": [
        ("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("CheckChip.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nswe"})]})]})])
    style.configure("CheckChip.TCheckbutton", background=theme.PAGE, foreground=theme.INK, font=fonts.semibold(10),
                    padding=(round(12 * s), round(7 * s)), focuscolor=theme.PAGE)
    style.map("CheckChip.TCheckbutton", foreground=[("selected", theme.PRIMARY)],
              background=[("active", theme.PAGE), ("pressed", theme.PAGE)], indicatorcolor=[])

    # 카드·타일·입력 칸·배지 (ttk.Frame)
    frames = {
        "Card": (14, theme.CARD, theme.BORDER, theme.PAGE),
        "Tile": (12, theme.CARD, theme.BORDER, theme.CARD),
        "Field": (10, theme.CARD, theme.BORDER_STRONG, theme.PAGE),
        "FieldFocus": (10, theme.CARD, theme.PRIMARY, theme.PAGE),
        "Field.Card": (10, theme.CARD, theme.BORDER_STRONG, theme.CARD),
        "FieldFocus.Card": (10, theme.CARD, theme.PRIMARY, theme.CARD),
        "Badge": (8, theme.CARD, theme.PRIMARY, theme.PAGE),
        **{f"Series{i}": (10, color, None, theme.PAGE) for i, color in enumerate(theme.SERIES)},
    }
    for name, (radius, fill, outline, on) in frames.items():
        r = round(radius * s)
        width = focus_width if name.startswith("FieldFocus") else line
        element = f"{name}.frame"
        _element(style, element, [shape(r, fill, outline, width, bg=on)], border=r + 1)
        style.layout(f"{name}.TFrame", [(element, {"sticky": "nswe"})])
        style.configure(f"{name}.TFrame", background=on)
    style.configure("FieldHint.TLabel", background=theme.CARD, foreground=theme.SUBTLE)
    style.configure("Badge.TLabel", background=theme.CARD, foreground=theme.PRIMARY, font=fonts.semibold(10))


# --- 위젯 ------------------------------------------------------------------------------------------
class Card(ttk.Frame):
    """흰 둥근 카드 (얇은 테두리). on: 카드가 놓인 바탕 (theme.PAGE | theme.CARD — 카드 안의 카드는 'Tile')."""

    def __init__(self, parent, *, on: str = theme.PAGE, padding: float = 18, **kw):
        s = scale_of(parent)
        pad = padding if isinstance(padding, tuple) else (padding, padding)
        super().__init__(parent, style="Card.TFrame" if on == theme.PAGE else "Tile.TFrame",
                         padding=tuple(round(p * s) for p in pad), **kw)
        self.title_label = self.count_label = None

    def header(self, title: str, count: str = "", *, pady: float = 10) -> ttk.Frame:
        """카드 제목 줄 ('선수 목록  128명'). 돌려준 틀의 오른쪽에 단추를 더 붙일 수 있다."""
        s = scale_of(self)
        bar = ttk.Frame(self, style="Surface.TFrame")
        bar.pack(fill="x", pady=(0, round(pady * s)))
        self.title_label = ttk.Label(bar, text=title, style="CardTitle.TLabel")
        self.title_label.pack(side="left")
        self.count_label = ttk.Label(bar, text=count, style="CardCount.TLabel")
        self.count_label.pack(side="left", padx=(round(8 * s), 0), pady=(round(2 * s), 0))
        return bar


class ActionButton(ttk.Button):
    """둥근 단추. kind: Primary | Secondary | Ghost | Link | SegOn | SegOff. on: 놓인 바탕."""

    kind = "Secondary"

    def __init__(self, parent, text: str = "", command=None, *, kind: str | None = None, on: str = theme.CARD,
                 icon_name: str | None = None, icon_color: str | None = None, icon_size: float = 16, **kw):
        kind = kind or self.kind
        if icon_name:
            color = icon_color or _BUTTONS[kind]["text"]
            kw.setdefault("image", icon(parent, icon_name, icon_size, color))
            kw.setdefault("compound", "left" if text else "image")
        super().__init__(parent, text=text, command=command, style=button_style(kind, on), **kw)


class PrimaryButton(ActionButton):
    """파란 바탕 흰 글씨 주 단추 (hover 때 진해진다)."""

    kind = "Primary"


class Chip(ActionButton):
    """필터 칩 '리그 전체 ▾'. 눌린(selected) 상태 = 필터가 걸렸거나 그 칩의 패널이 열려 있다."""

    kind = "Chip"

    def __init__(self, parent, text: str, command=None, *, on: str = theme.PAGE, **kw):
        muted = icon(parent, "chevron", 14, theme.MUTED)
        blue = icon(parent, "chevron", 14, theme.PRIMARY)
        super().__init__(parent, text=text, command=command, on=on, image=(muted, "selected", blue),
                         compound="right", **kw)

    def set_selected(self, flag: bool) -> None:
        self.state(["selected" if flag else "!selected"])


class CheckChip(ttk.Checkbutton):
    """체크 상자가 든 칩 ('23세 이하')."""

    def __init__(self, parent, text: str, variable, command=None, **kw):
        super().__init__(parent, text=text, variable=variable, command=command, style="CheckChip.TCheckbutton",
                         takefocus=1, **kw)


class SearchField(ttk.Frame):
    """둥근 입력 칸: 돋보기 아이콘 + 테두리 없는 Entry + 자리표시 글. 포커스를 받으면 테두리가 파랗게 바뀐다.

    .entry 가 실제 ttk.Entry (연관검색어 Autocomplete 는 여기에 붙이고, 팝업 위치는 이 틀을 기준으로 잡는다).
    """

    def __init__(self, parent, textvariable, *, placeholder: str = "", icon_name: str | None = "search",
                 on: str = theme.PAGE, width: int = 16, font=None, pady: float = 7):
        s = scale_of(parent)
        self.variable = textvariable
        self._styles = ("Field.TFrame", "FieldFocus.TFrame") if on == theme.PAGE else (
            "Field.Card.TFrame", "FieldFocus.Card.TFrame")
        super().__init__(parent, style=self._styles[0], padding=(round(12 * s), round(pady * s)))
        if icon_name:
            self.icon = ttk.Label(self, image=icon(parent, icon_name, 18, theme.MUTED), style="Card.TLabel")
            self.icon.pack(side="left", padx=(0, round(10 * s)))
            self.icon.bind("<Button-1>", lambda _e: self.entry.focus_set())
        options = {"font": font} if font else {}
        self.entry = ttk.Entry(self, textvariable=textvariable, style="Bare.TEntry", width=width, **options)
        self.entry.pack(side="left", fill="x", expand=True)
        self.hint = ttk.Label(self, text=placeholder, style="FieldHint.TLabel", **options)
        self.hint.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _e: self.configure(style=self._styles[1]), add="+")
        self.entry.bind("<FocusOut>", lambda _e: self.configure(style=self._styles[0]), add="+")
        textvariable.trace_add("write", lambda *_: self._refresh_hint())
        self._refresh_hint()

    def _refresh_hint(self):
        if self.variable.get() or not self.hint.cget("text"):
            self.hint.place_forget()
        else:
            self.hint.place(in_=self.entry, x=round(2 * scale_of(self)), rely=0.5, anchor="w")


class Tooltip:
    """위젯 위에 잠시 머물면 뜨는 작은 설명 (접힌 사이드바의 아이콘 메뉴). enabled() 가 False 면 띄우지 않는다."""

    DELAY_MS = 400

    def __init__(self, widget, text, *, enabled=lambda: True):
        self.widget, self.text, self.enabled = widget, text, enabled
        self.tip = None
        self.after_id = None
        widget.bind("<Enter>", lambda _e: self._schedule(), add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
            widget.bind(event, lambda _e: self.hide(), add="+")

    def _schedule(self):
        self.hide()
        if self.enabled():
            self.after_id = self.widget.after(self.DELAY_MS, self.show)

    def show(self):
        self.after_id = None
        if not self.widget.winfo_ismapped():
            return
        s = scale_of(self.widget)
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        tk.Label(self.tip, text=self.text() if callable(self.text) else self.text, background=theme.INK,
                 foreground=theme.WHITE, padx=round(8 * s), pady=round(4 * s), font=("TkDefaultFont", 9)).pack()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() + round(6 * s)
        y = self.widget.winfo_rooty() + (self.widget.winfo_height() - self.tip.winfo_reqheight()) // 2
        self.tip.geometry(f"+{x}+{y}")

    def hide(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


class NavItem(ttk.Button):
    """사이드바 메뉴 한 줄: 아이콘 + 글. 활성(selected)이면 옅은 파란 알약 바탕에 파란 글씨.

    접힌 사이드바(compact)에서는 아이콘만 보이고, 글은 마우스를 올리면 툴팁으로 나온다.
    """

    def __init__(self, parent, text: str, icon_name: str, command=None):
        ink = icon(parent, icon_name, 20, theme.INK)
        blue = icon(parent, icon_name, 20, theme.PRIMARY)
        super().__init__(parent, text="  " + text, command=command, style="Nav.TButton", image=(ink, "selected", blue),
                         compound="left")
        self.title = text
        self.label = text
        self.compact = False
        self.tooltip = Tooltip(self, lambda: self.label, enabled=lambda: self.compact)

    @property
    def active(self) -> bool:
        return self.instate(["selected"])

    def set_active(self, flag: bool) -> None:
        self.state(["selected" if flag else "!selected"])

    def set_text(self, text: str) -> None:
        self.label = text
        self._render()

    def set_compact(self, flag: bool) -> None:
        self.compact = flag
        self._render()

    def _render(self):
        self.configure(text="" if self.compact else "  " + self.label, compound="image" if self.compact else "left")

    def text(self) -> str:
        return self.label


class StatTile(ttk.Frame):
    """숫자 타일 ('출전 / 28'): 테두리 있는 둥근 상자에 굵은 파란 숫자."""

    def __init__(self, parent, label: str, *, on: str = theme.CARD):
        s = scale_of(parent)
        super().__init__(parent, style="Tile.TFrame" if on == theme.CARD else "Card.TFrame",
                         padding=(round(8 * s), round(9 * s)))
        self.label = ttk.Label(self, text=label, style="StatLabel.TLabel", anchor="center")
        self.label.pack(fill="x")
        self.value = ttk.Label(self, text="-", style="Stat.TLabel", anchor="center")
        self.value.pack(fill="x")

    def set(self, value: object, label: str | None = None) -> None:
        self.value.configure(text="-" if value is None else f"{value:,}" if isinstance(value, int) else str(value))
        if label is not None:
            self.label.configure(text=label)


class Flow(ttk.Frame):
    """자식을 왼쪽부터 늘어놓고, 너비가 모자라면 다음 줄로 넘기는 틀 (필터 칩 줄, 필터 패널의 입력 칸).

    창 너비가 어떻든 칸이 잘리거나 겹치지 않게 한다. 자식은 add() 로 더하고, 이 틀은 grid/pack 으로 가로를 채운다.
    """

    def __init__(self, parent, *, gap: float = 10, row_gap: float = 10, style: str = "TFrame"):
        s = scale_of(parent)
        super().__init__(parent, style=style, height=1)
        self.gap, self.row_gap = round(gap * s), round(row_gap * s)
        self.items: list[tuple] = []
        self._pending = None
        self.bind("<Configure>", lambda _e: self._schedule(), add="+")

    def add(self, widget, *, gap: float | None = None):
        """gap: 앞 칸과의 간격(논리 px). 없으면 기본 간격."""
        self.items.append((widget, None if gap is None else round(gap * scale_of(self))))
        widget.bind("<Configure>", lambda _e: self._schedule(), add="+")
        self._schedule()
        return widget

    def _schedule(self):
        if self._pending is None:
            self._pending = self.after_idle(self.reflow)

    def reflow(self):
        self._pending = None
        width = self.winfo_width() if self.winfo_ismapped() else 10 ** 6
        rows, row, x = [], [], 0
        for widget, gap in self.items:
            w = widget.winfo_reqwidth()
            step = (self.gap if gap is None else gap) if row else 0
            if row and x + step + w > width:
                rows.append(row)
                row, x, step = [], 0, 0
            row.append((widget, x + step))
            x += step + w
        if row:
            rows.append(row)
        y = 0
        for row in rows:
            height = max(widget.winfo_reqheight() for widget, _x in row)
            for widget, x in row:
                widget.place(x=x, y=y + (height - widget.winfo_reqheight()) // 2)
            y += height + self.row_gap
        total = max(1, y - self.row_gap if rows else 1)
        if int(self.cget("height")) != total:
            self.configure(height=total)


class Badge(ttk.Frame):
    """테두리만 파란 작은 배지 ('데이터 기준 2026.07')."""

    def __init__(self, parent, text: str, icon_name: str = "db"):
        s = scale_of(parent)
        super().__init__(parent, style="Badge.TFrame", padding=(round(12 * s), round(6 * s)))
        ttk.Label(self, image=icon(parent, icon_name, 18, theme.PRIMARY), style="Badge.TLabel").pack(
            side="left", padx=(0, round(8 * s)))
        self.label = ttk.Label(self, text=text, style="Badge.TLabel")
        self.label.pack(side="left")


def divider(parent, *, height: float = 22, vertical: bool = True) -> ttk.Frame:
    """얇은 구분선 (세로면 높이 height 의 1px 선)."""
    s = scale_of(parent)
    thickness = max(1, round(s))
    if vertical:
        return ttk.Frame(parent, style="Rule.TFrame", width=thickness, height=round(height * s))
    return ttk.Frame(parent, style="Rule.TFrame", height=thickness)


class MiniPitch(tk.Canvas):
    """'주요 포지션' 미니 경기장 (가로, 공격 = 오른쪽): 흰 바탕 회색 선, 자리에 파란 점과 옅은 파란 후광.

    Pillow 로 부드럽게 그린 그림 한 장을 캔버스에 놓는다. 크기가 바뀌면 다시 그린다 (작은 그림이라 빠르다).
    """

    def __init__(self, parent, *, font, height: float = 170, on: str = theme.CARD):
        s = scale_of(parent)
        super().__init__(parent, height=round(height * s), background=on, highlightthickness=0, borderwidth=0)
        self.scale = s
        self.font = font
        self.spot: tuple[str, float, float] | None = None
        self.photo = None
        self._pending = None
        self.bind("<Configure>", lambda _e: self._schedule())

    def set(self, spot) -> None:
        self.spot = spot
        self._schedule()

    def _schedule(self):
        if self._pending is None:
            self._pending = self.after_idle(self.redraw)

    def redraw(self):
        self._pending = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20 or h < 20:
            return
        s = self.scale
        pw = min(w, round(h * 1.55))          # 경기장 비율 (105 x 68)
        ph = round(pw / 1.55)
        image = render_pitch(pw, ph, self.spot, s)
        self.photo = ImageTk.PhotoImage(image, master=self)
        self.delete("all")
        self.create_image(w // 2, h // 2, image=self.photo, anchor="center")
        if self.spot:
            code, x, y = self.spot
            family, size, *rest = self.font
            font = (family, size if len(code) <= 2 else size - 2, *rest)      # 'AMR' 같은 세 글자는 점 안에 맞게
            self.create_text((w - pw) // 2 + x * pw, (h - ph) // 2 + y * ph, text=code, fill=theme.WHITE,
                             font=font, tags=("code",))


def render_pitch(w: int, h: int, spot, s: float) -> Image.Image:
    W, H = w * SS, h * SS
    image = Image.new("RGB", (W, H), theme.CARD)            # 불투명: 캔버스 바탕(카드)과 같은 색
    d = ImageDraw.Draw(image)
    line = _rgba(theme.BORDER_STRONG)
    lw = max(SS, round(1.2 * s * SS))
    m = lw
    d.rounded_rectangle([m, m, W - 1 - m, H - 1 - m], radius=round(6 * s * SS), fill=_rgba(theme.CARD),
                        outline=line, width=lw)
    d.line([(W / 2, m), (W / 2, H - m)], fill=line, width=lw)
    r = H * 0.16
    d.ellipse([W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r], outline=line, width=lw)
    for left in (True, False):
        bx = (m, W * 0.16) if left else (W * 0.84, W - m)
        d.rectangle([bx[0], H * 0.22, bx[1], H * 0.78], outline=line, width=lw)
        gx = (m, W * 0.055) if left else (W * 0.945, W - m)
        d.rectangle([gx[0], H * 0.38, gx[1], H * 0.62], outline=line, width=lw)
        cx = W * 0.16 if left else W * 0.84
        d.arc([cx - r * 0.6, H / 2 - r * 0.8, cx + r * 0.6, H / 2 + r * 0.8], start=-60 if left else 120,
              end=60 if left else 240, fill=line, width=lw)
    if spot:
        _code, x, y = spot
        cx, cy = x * W, y * H
        halo, dot = 30 * s * SS, 17 * s * SS
        d.ellipse([cx - halo, cy - halo, cx + halo, cy + halo], fill=_rgba(theme.PRIMARY_FILL))
        d.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=_rgba(theme.PRIMARY))
    return image.resize((w, h), Image.LANCZOS)
