# -*- coding: utf-8 -*-
"""261205-33(디자인 SOT §2.26·발표 SOT §6.7): 쪽 색 고르기 — 본화면 보기 탭 `쪽 색 ▾` 와 발표 띠 `쪽 색` 이 같은 메뉴를 쓴다."""
from __future__ import annotations

from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu

from viewer import page_color as PC
from viewer.i18n import tr


def labels() -> dict:
    return {"default": tr("기본(흰 종이)"), "sepia": tr("세피아"), "dark": tr("어둡게")}


def build_menu(parent, current, on_pick, name: str) -> QMenu:
    """세 값 메뉴 — `current()` 로 체크를 맞추고, 고르면 `on_pick(mode)`."""
    m = QMenu(parent)
    m.setObjectName(name)
    grp = QActionGroup(m)
    grp.setExclusive(True)
    acts = {}
    for mode, label in labels().items():
        a = QAction(label, m)
        a.setCheckable(True)
        a.setObjectName(name + "_" + mode)
        a.triggered.connect(lambda _c=False, md=mode: on_pick(md))
        grp.addAction(a)
        m.addAction(a)
        acts[mode] = a

    def _sync():
        cur = PC.norm(current())
        for md, a in acts.items():
            a.setChecked(md == cur)
    m.aboutToShow.connect(_sync)
    _sync()
    m._pc_acts = acts
    m._pc_sync = _sync
    return m


# ---- 본화면(MainWindow) -------------------------------------------------------------

def is_dark_theme() -> bool:
    try:
        from viewer import theme as _t
        return bool(_t.is_dark())
    except Exception:
        return False


def install_view(win, m_view) -> QAction:
    """보기 탭 `쪽 색 ▾` — 기본 동작 없는 메뉴 단추(디자인 SOT §2.25 R1)."""
    act = QAction(tr("쪽 색"), win)
    act.setObjectName("view_page_color")
    menu = build_menu(win, lambda: PC.screen(), lambda md: pick_screen(win, md), "page_color_menu")
    act.setMenu(menu)
    m_view.addAction(act)
    win._page_color_act = act
    win._page_color_menu = menu
    return act


def pick_screen(win, mode) -> None:
    """보기 탭에서 고름 — 설정에 남기고 본화면을 다시 그린다."""
    win._prefs["page_color"] = PC.norm(mode)
    try:
        win._save_settings_now()
    except Exception:
        pass
    apply_screen(win)


def apply_screen(win, dark=None) -> None:
    """설정·테마로 본화면 쪽 색을 정하고, 바뀌었으면 보이는 그림을 다시 그린다(테마를 바꿀 때도 부른다)."""
    if dark is None:
        dark = is_dark_theme()
    mode = PC.resolve(win._prefs.get("page_color"), bool(dark))
    if not PC.set_screen(mode):
        return
    for mv in getattr(win, "_mv", []) or []:
        try:
            if getattr(mv, "_doc", None) is not None:
                mv._render_current()
        except Exception:
            pass
    for tl in (getattr(win, "page_thumbs", None), getattr(win, "page_thumbs_right", None)):
        try:
            if tl is not None:
                tl._rerender_all()
        except Exception:
            pass
