"""관심 선수 화면: 이번 실행에서 ☆ 를 누른 선수 목록 (메모리에만, GUI 는 DB 에 쓰지 않는다).

목록에서 커리어를 열거나, 비교에 더하거나, 관심을 해제한다.
"""

from __future__ import annotations

from tkinter import ttk

from .. import logic, theme
from ..common import clear_tree, make_tree
from ..components import ActionButton, Card, PrimaryButton, avatar_photo, scale_of


class FavouritesView(ttk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        s = scale_of(parent)
        card = Card(self, padding=(18, 16))
        card.pack(fill="both", expand=True)
        head = card.header(logic.FAVOURITES_TITLE)
        self.count = card.count_label
        self.career_btn = PrimaryButton(head, "커리어 보기", command=self.open_selected)
        self.career_btn.pack(side="right")
        self.compare_btn = ActionButton(head, "비교에 추가", command=self.add_selected_to_compare)
        self.compare_btn.pack(side="right", padx=(0, round(8 * s)))
        self.remove_btn = ActionButton(head, "관심 해제", command=self.remove_selected, kind="Ghost",
                                       icon_name="star_fill", icon_color=theme.PRIMARY, icon_size=16)
        self.remove_btn.pack(side="right", padx=(0, round(8 * s)))
        columns = (("name", "선수", 200, True), ("pos", "포지션", 120), ("club", "소속", 200, True),
                   ("nat", "국적", 140, True), ("age", "나이", 56), ("value", "시장가치", 96), ("star", "관심", 56))
        self.tree = make_tree(card, columns, height=10, left=("name", "pos", "club", "nat"), center=("age", "star"),
                              tree_column=("", 50), style="Players.Treeview", pad=(0, 0))
        self.tree.tag_configure("zebra1", background=theme.ZEBRA)
        self.tree.bind("<Double-1>", self.on_double)
        self.tree.bind("<Return>", lambda _e: self.open_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.refresh_buttons())
        self.empty = ttk.Label(self.tree, text=logic.FAVOURITES_EMPTY, style="Empty.TLabel", justify="center",
                               anchor="center")
        ttk.Label(self, text=f"관심 선수는 {logic.FAVOURITES_NOTE}. 이 프로그램은 DB 를 읽기만 하며 아무것도 저장하지 않습니다.",
                  style="Status.TLabel").pack(anchor="w", pady=(round(10 * s), 0))
        app.favourite_listeners.append(self.refresh)
        self.refresh()

    def header_text(self):
        return logic.FAVOURITES_TITLE, logic.FAVOURITES_SUBTITLE

    def on_show(self):
        self.refresh()

    def refresh(self):
        selected = self.selected_pid()
        clear_tree(self.tree)
        for i, (pid, info) in enumerate(self.app.favourites.items()):
            self.tree.insert("", "end", iid=str(pid), tags=(f"zebra{i % 2}",),
                             image=avatar_photo(self.tree, info["name"], 30, pid), values=logic.favourite_row(info))
        self.count.configure(text=f"{len(self.app.favourites)}명")
        if self.app.favourites:
            self.empty.place_forget()
            iid = str(selected) if selected in self.app.favourites else self.tree.get_children()[0]
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        else:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")
        self.refresh_buttons()

    def refresh_buttons(self):
        flag = ["!disabled"] if self.tree.selection() else ["disabled"]
        for button in (self.career_btn, self.compare_btn, self.remove_btn):
            button.state(flag)

    def selected_pid(self) -> int | None:
        selection = self.tree.selection() if hasattr(self, "tree") else ()
        return int(selection[0]) if selection else None

    def on_double(self, event):
        if self.tree.identify_row(event.y):
            self.open_selected()

    def open_selected(self):
        pid = self.selected_pid()
        if pid is not None:
            self.app.open_career(pid, origin="favourites")

    def add_selected_to_compare(self):
        pid = self.selected_pid()
        if pid is None:
            return None
        return self.app.add_to_compare(pid, self.app.favourites[pid]["name"])

    def remove_selected(self):
        pid = self.selected_pid()
        if pid is not None:
            self.app.toggle_favourite(self.app.favourites[pid])
