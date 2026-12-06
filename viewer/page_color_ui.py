# -*- coding: utf-8 -*-
"""261205-33·-44(디자인 SOT §2.26·발표 SOT §6.7): 바탕색 고르기 — 본화면 보기 탭 `바탕색 ▾`·PDF 우클릭 메뉴 셋의 `바탕색 ▸`·
발표 띠 `바탕색` 이 같은 네 값 메뉴(맨 위 자동)를 쓴다."""
from __future__ import annotations

from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu

from viewer import page_color as PC
from viewer.i18n import tr


def labels() -> dict:
    """값 → 화면 이름. 차례의 원본은 `PC.CHOICES` 하나(261205-58, 점검 261205-47 L6) — 여기는 이름만 갖는다."""
    names = {"auto": tr("자동"), "default": tr("흰색"), "sepia": tr("세피아"), "dark": tr("검은색")}
    return {c: names[c] for c in PC.CHOICES}


def build_menu(parent, current, on_pick, name: str) -> QMenu:
    """네 값 메뉴 — `current()`(고른 값)로 체크를 맞추고, 고르면 `on_pick(고른 값)`."""
    m = QMenu(parent)
    return fill_menu(m, current, on_pick, name)


def fill_menu(m, current, on_pick, name: str):
    """있는 메뉴(우클릭 하위 `CtxMenu` 포함)에 네 값을 채운다."""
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
        cur = PC.norm_choice(current())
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
    """보기 탭 `바탕색 ▾` — 기본 동작 없는 메뉴 단추(디자인 SOT §2.25 R1)."""
    act = QAction(tr("바탕색"), win)
    act.setObjectName("view_page_color")
    menu = build_menu(win, lambda: screen_choice(win), lambda md: pick_screen(win, md), "page_color_menu")
    act.setMenu(menu)
    m_view.addAction(act)
    win._page_color_act = act
    win._page_color_menu = menu
    return act


def screen_choice(win) -> str:
    """본화면에서 고른 값(설정 `page_color`, 옛 `None` 은 흰색)."""
    return PC.norm_choice(win._prefs.get("page_color"))


def add_ctx_menu(menu, win):
    """261205-44(디자인 SOT §2.9.8 표 '보기' 첫 줄): PDF 우클릭 메뉴의 보기 묶음 맨 위 `바탕색 ▸` — 보기 탭과 같은 네 값."""
    if win is None or not hasattr(win, "_prefs"):
        return None
    sub = menu.sub(tr("바탕색")) if hasattr(menu, "sub") else menu.addMenu(tr("바탕색"))
    try:
        from viewer.widgets.icons import themed_icon
        sub.menuAction().setIcon(themed_icon("page_color"))
    except Exception:
        pass
    return fill_menu(sub, lambda: screen_choice(win), lambda md: pick_screen(win, md), "ctx_page_color_menu")


def pick_screen(win, mode) -> None:
    """보기 탭·우클릭에서 고름 — 설정에 남기고 본화면을 다시 그린다."""
    win._prefs["page_color"] = PC.norm_choice(mode)
    try:
        win._save_settings_now()
    except Exception:
        pass
    apply_screen(win)


def apply_screen(win, dark=None) -> None:
    """설정·테마로 본화면 바탕색을 정하고, 바뀌었으면 보이는 그림을 다시 그린다(테마를 바꿀 때도 부른다 — `auto` 만 따라간다)."""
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
                tl.restyle()                 # 261205-42: 옛 색 표지 그림도 버린다
        except Exception:
            pass
