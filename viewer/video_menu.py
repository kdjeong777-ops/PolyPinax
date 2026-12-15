"""동영상 메뉴 — 사진 모드 책갈피창·썸네일 줄·본문에서 동영상만 골랐을 때 (동영상 보기 SOT §4.9, 261211-103 P1).

사진 메뉴(`PhotoMixin._photo_menu_fill`)는 그림 작업(저장·변환·인쇄·회전 저장·크롭·OCR·꾸밈) 중심이라 동영상에 닿으면 안 된다 —
동영상만 고른 메뉴는 이 함수가 **파일 작업·보기**만 채운다. 묶음 차례는 사진 메뉴와 같다(디자인 SOT §2.9.8 — save·file·view·edit·tool).
사진과 동영상을 섞어 고르면 사진 메뉴(그림만 대상)가 뜬다 — 동영상은 그 메뉴의 그림 작업에서 빠진다.
"""
from __future__ import annotations

from PyQt6.QtCore import QTimer

from viewer.i18n import tr


def fill(mw, menu, videos: list, where: str, extra: dict) -> None:
    extra = extra or {}
    n = len(videos)
    one = videos[0] if n == 1 else None
    many = n > 1
    edit = mw.bookmark_tree.is_edit_mode()

    def act(text, cb, enabled=True, tip=None):
        a = menu.addAction(text)
        a.setEnabled(bool(enabled))
        if tip:
            a.setToolTip(tip)
        if cb is not None:
            a.triggered.connect(lambda _=False, f=cb: QTimer.singleShot(0, f))
        return a

    menu.group("save")
    mw._photo_xfer_menu(menu, videos)                       # 폴더로 복사·이동(사진 보기 SOT §4.41 — 동영상도 같은 길)
    menu.group("file")
    act(mw._kt(tr("파일 탐색기 열기"), "reveal"), lambda p=videos[0]: mw.bookmark_tree._reveal_in_explorer(p))
    if extra.get("new_folder"):
        act(mw._kt(tr("새 폴더 만들기"), "new_folder"), extra["new_folder"])
    menu.group("view")
    if extra.get("split"):
        act(extra["split"][0], extra["split"][1])
    elif not getattr(mw, "_split_on", False):
        act(mw._kt(tr("2단 보기"), "toggle_split"), mw._view_as_split)
    menu.group("edit")
    ren = extra.get("rename") or (lambda p=videos[0]: mw._photo_rename(p))
    act(mw._kt(tr("이름 변경"), "rename_item") if one else tr("이름 변경"), ren, bool(one),
        None if one else tr("하나를 고르면 이름을 바꿉니다."))
    if extra.get("delete"):
        act(mw._kt(tr("삭제"), "Del"), extra["delete"])
    else:
        a = act(mw._kt(tr('삭제 ({n}개)').format(n=n) if many else tr("삭제"), "Del"),
                lambda ps=list(videos): mw._photo_delete(ps), edit)
        if not edit:
            a.setToolTip(tr("편집 모드에서 지울 수 있습니다."))
    menu.group("tool")
    act(mw._kt(tr("즐겨찾기에 추가"), "fav_add_file") if one else tr("즐겨찾기에 추가"),
        (lambda p=one: mw._add_file_favorite(p)) if one else None, bool(one))
