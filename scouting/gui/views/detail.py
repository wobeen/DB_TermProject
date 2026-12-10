"""검색 화면 오른쪽의 선수 프로필 카드: 이니셜 아바타, 이름, 포지션, 소속 | 국적, 나이·신장·주발,
최근 리그 시즌 출전/득점/도움 타일, 시장가치 추이, '커리어 전체 보기'.

자료는 SearchView 가 백그라운드 작업(player_card, valuation_history, career_seasons)으로 읽어 show() 로 넘긴다.
"""

from __future__ import annotations

from tkinter import ttk

from .. import logic, theme
from ..components import ActionButton, Card, PrimaryButton, StatTile, icon, scale_of
from .charts import ValueTrendChart

CHART_MIN_HEIGHT = 170        # 논리 px: 시장가치 추이 카드가 이보다 좁아지면 접는다


class DetailPanel(Card):
    def __init__(self, parent, app, *, on_career, on_compare):
        super().__init__(parent, padding=20)
        self.app = app
        s = scale_of(parent)
        self.card: dict | None = None
        self.tiles_data: dict | None = None

        self.content = ttk.Frame(self, style="Surface.TFrame")
        self.content.pack(fill="both", expand=True)
        info = ttk.Frame(self.content, style="Surface.TFrame")
        info.pack(fill="x")
        name_row = ttk.Frame(info, style="Surface.TFrame")
        name_row.pack(fill="x")
        self.star_btn = ActionButton(name_row, kind="Ghost", icon_name="star", icon_color=theme.MUTED,
                                     icon_size=20, command=self.toggle_star)
        self.star_btn.pack(side="right", anchor="n")
        self.name_label = ttk.Label(name_row, text="", style="Name.TLabel", wraplength=round(360 * s))
        self.name_label.pack(side="left", anchor="w")
        # 사진 자리가 없으니 이름은 카드 너비를 다 쓴다 (별 단추 자리만 빼고 줄바꿈)
        info.bind("<Configure>", lambda e: self.name_label.configure(
            wraplength=max(round(120 * s), e.width - self.star_btn.winfo_reqwidth() - round(8 * s))), add="+")
        self.pos_label = ttk.Label(info, text="", style="PosCaps.TLabel")
        self.pos_label.pack(anchor="w", pady=(round(2 * s), 0))
        self.club_label = ttk.Label(info, text="", style="Card.TLabel", font=app.fonts.semibold(11))
        self.club_label.pack(anchor="w", pady=(round(8 * s), 0))
        self.facts_label = ttk.Label(info, text="", style="CardBodyMuted.TLabel")
        self.facts_label.pack(anchor="w", pady=(round(6 * s), 0))

        tiles_head = ttk.Frame(self.content, style="Surface.TFrame")
        tiles_head.pack(fill="x", pady=(round(18 * s), round(6 * s)))
        ttk.Label(tiles_head, text="최근 리그 시즌", style="CardStrong.TLabel").pack(side="left")
        self.season_label = ttk.Label(tiles_head, text="", style="CardMuted.TLabel")
        self.season_label.pack(side="right")
        tiles = ttk.Frame(self.content, style="Surface.TFrame")
        tiles.pack(fill="x")
        self.tiles = []
        for i, label in enumerate(("출전", "득점", "도움")):
            tile = StatTile(tiles, label)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else round(10 * s), 0))
            tiles.columnconfigure(i, weight=1, uniform="tile")
            self.tiles.append(tile)

        actions = ttk.Frame(self.content, style="Surface.TFrame")
        actions.pack(side="bottom", fill="x", pady=(round(14 * s), 0))
        self.career_btn = PrimaryButton(actions, "커리어 전체 보기", command=on_career)
        self.career_btn.pack(side="left", fill="x", expand=True)
        self.compare_btn = ActionButton(actions, "비교에 추가", command=on_compare)
        self.compare_btn.pack(side="left", padx=(round(10 * s), 0))

        self.fixed_rows = (info, tiles_head, tiles, actions)
        self.chart_card = chart_card = Card(self.content, on=theme.CARD, padding=(14, 12))
        chart_card.pack(fill="both", expand=True, pady=(round(14 * s), 0))
        head = chart_card.header("시장가치 추이", pady=4)
        self.value_now = ttk.Label(head, text="", style="CardMuted.TLabel")
        self.value_now.pack(side="right")
        self.chart = ValueTrendChart(chart_card, app, height=round(180 * s))
        self.chart.widget.pack(fill="both", expand=True)
        self.content.bind("<Configure>", lambda e: self._fit_chart(e.height), add="+")

        self.empty = ttk.Label(self, text=logic.DETAIL_EMPTY, style="Empty.TLabel", anchor="center", justify="center")
        self.app.favourite_listeners.append(self.refresh_star)
        self.clear()

    def _fit_chart(self, height: int):
        """창이 낮아 차트 자리가 너무 좁으면 축 글자가 겹치므로 차트 카드를 접는다 (이름·타일·단추가 먼저)."""
        s = scale_of(self)
        fixed = sum(w.winfo_reqheight() for w in self.fixed_rows) + round(50 * s)
        show = height - fixed >= round(CHART_MIN_HEIGHT * s)
        if show != bool(self.chart_card.winfo_manager()):
            if show:
                self.chart_card.pack(fill="both", expand=True, pady=(round(14 * s), 0))
            else:
                self.chart_card.pack_forget()

    # --- 상태 -----------------------------------------------------------------------------
    @property
    def player_id(self) -> int | None:
        return self.card["player_id"] if self.card else None

    def clear(self):
        """빈 안내가 카드 전체를 덮는다. 단추들은 표에서 고른 행에 작용하므로 끄지 않는다."""
        self.card = None
        self.empty.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.empty.lift()

    def show(self, card, valuations, league_rows):
        if not card:
            self.clear()
            return
        self.card = card
        self.empty.place_forget()
        self.name_label.configure(text=card["name"])
        self.pos_label.configure(text=logic.position_caps(card))
        self.club_label.configure(text=logic.club_nat_line(card))
        self.facts_label.configure(text=logic.profile_facts(card))
        self.tiles_data = logic.stat_tiles(league_rows)
        if self.tiles_data:
            self.season_label.configure(text=f"{self.tiles_data['season']} 시즌 · 수록 리그")
            for tile, (label, value) in zip(self.tiles, self.tiles_data["tiles"]):
                tile.set(value, label)
        else:
            self.season_label.configure(text="수록 리그 기록 없음")
            for tile in self.tiles:
                tile.set(None)
        self.value_now.configure(text=f"현재 {logic.eur(card['latest_value_eur'])}")
        self.chart.show(valuations)
        self.refresh_star()

    def refresh_star(self):
        starred = self.card is not None and self.app.is_favourite(self.card["player_id"])
        name, color = ("star_fill", theme.PRIMARY) if starred else ("star", theme.MUTED)
        self.star_btn.configure(image=icon(self, name, 20, color))

    def toggle_star(self):
        if self.card:
            self.app.toggle_favourite(self.card)
