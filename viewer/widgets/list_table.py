"""목록 표 공용 꾸밈 — 명함찾기 목록 표와 같은 한 벌(화면 디자인 SOT §2.8 '목록 표', 261211-135).

평평한 줄(세로·가로 격자선 없음), 머리말은 옅은 회색 띠, 줄은 아주 옅게 번갈아, 고른 줄은 회색 톤(진한 파랑 아님).
색은 테마별(밝음·어둠) 한 표 `LIST_TABLE_COLORS` — 명함찾기 세부내용 카드(`DETAIL_BG`)도 이 표를 쓴다.
"""
from __future__ import annotations

LIST_TABLE_COLORS = {   # 띠(머리말)·띠 글·테두리 / 본문 / 메모 / 고른 줄 — 회색 톤(디자인 SOT §2.5 '명함 세부 카드', 261120-4)
    "light": {"head": "#e4e4e4", "head_fg": "#1a1a1a", "border": "#c8c8c8", "body": "#f5f5f5", "memo": "#ffffff",
              "sel": "#d8d8d8", "sel_fg": "#1a1a1a"},
    "dark": {"head": "#2b2b2e", "head_fg": "#e6e6e6", "border": "#4a4a50", "body": "#2e2e31", "memo": "#1e1e20",
             "sel": "#424247", "sel_fg": "#ffffff"},
}


def theme_colors(pal=None) -> dict:
    """지금 테마의 색 한 벌 — 창 바탕이 어두우면 dark."""
    if pal is None:
        from PyQt6.QtWidgets import QApplication
        pal = QApplication.palette()
    return LIST_TABLE_COLORS["dark" if pal.color(pal.ColorRole.Window).lightness() < 128 else "light"]


def table_css(c: dict) -> str:
    """목록 표 QSS — 줄은 메모 바탕·본문 바탕 번갈아, 격자선 없음, 고른 줄 = 회색(창이 뒤로 가도 같음), 머리말 = 띠 색."""
    return ("QTableView{background:%(memo)s;alternate-background-color:%(body)s;border:1px solid %(border)s;"
            "gridline-color:%(border)s;selection-background-color:%(sel)s;selection-color:%(sel_fg)s;outline:0;}"
            "QTableView::item{padding:2px 4px;border:none;}"
            "QTableView::item:selected{background:%(sel)s;color:%(sel_fg)s;}"
            "QTableView QHeaderView::section{background:%(head)s;color:%(head_fg)s;border:none;"
            "border-right:1px solid %(border)s;border-bottom:1px solid %(border)s;padding:4px 6px;}"
            # 정렬 화살표는 글 오른쪽(windows11 스타일은 글 위에 그려 머리말이 높아진다)
            "QTableView QHeaderView::up-arrow, QTableView QHeaderView::down-arrow"
            "{subcontrol-origin:padding;subcontrol-position:center right;width:9px;height:9px;}" % c)


def style_list_table(table) -> None:
    """표 하나에 목록 표 꾸밈을 입힌다 — 테마가 바뀌면 다시 부른다(같은 값이면 다시 넣지 않음)."""
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    css = table_css(theme_colors())
    if table.styleSheet() != css:
        table.setStyleSheet(css)
