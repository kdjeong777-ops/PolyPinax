"""동영상 메뉴 — 사진 모드 책갈피창·썸네일 줄·본문에서 동영상만 골랐을 때 (동영상 보기 SOT §4.9, 261211-103 P1).

사진 메뉴(`PhotoMixin._photo_menu_fill`)는 그림 작업(저장·변환·인쇄·회전 저장·크롭·OCR·꾸밈) 중심이라 동영상에 닿으면 안 된다 —
동영상만 고른 메뉴는 이 함수가 **파일 작업·보기**만 채운다. 묶음 차례는 사진 메뉴와 같다(디자인 SOT §2.9.8 — save·file·view·edit·tool).
사진과 동영상을 섞어 고르면 사진 메뉴(그림만 대상)가 뜬다 — 동영상은 그 메뉴의 그림 작업에서 빠진다.
"""
from __future__ import annotations

from PyQt6.QtCore import QTimer

from viewer.i18n import tr


def autoplay_toggle(mw) -> bool:
    """261211-167: `picture.video_autoplay` 뒤집기(본문 우클릭) — 환경설정 '동영상을 고르면 바로 재생' 과 같은 키. 다음에 고르는 동영상부터."""
    pic = mw._photo_prefs()
    pic["video_autoplay"] = not bool(pic.get("video_autoplay", False))
    return pic["video_autoplay"]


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
    # 261211-103 P5(동영상 보기 SOT §4.10~§4.12): 원본은 그대로 — 같은 폴더에 새 파일
    from viewer import video_edit
    act(tr("지금 프레임을 사진으로"), (lambda p=one: video_edit.ui_save_frame(mw, p)) if one else None, bool(one),
        tr("본문에서 보고 있는 자리(아니면 앞부분)의 한 장면을 원본 해상도 사진으로 — 촬영 시각·장비·위치를 옮깁니다."))
    act(tr("구간 잘라 새 파일로"), (lambda p=one: video_edit.ui_cut(mw, p)) if one else None, bool(one),
        tr("다시 압축하지 않고(화질 그대로) 시작~끝을 새 파일로 — 본문에서 I·O 로 표시한 구간이 먼저 채워집니다."))
    # 261211-166(동영상 보기 SOT §4.21): 영상 전체 크롭 — 다시 압축해 원본 자리에, 원본은 `_원본`
    act(tr("크롭"), (lambda p=one: video_edit.ui_crop(mw, p)) if one else None, bool(one),
        tr("영상 전체를 틀로 잘라 다시 압축합니다 — 자른 파일이 원본 자리에 들어가고 원본은 '_원본' 폴더로 옮깁니다."))
    # 261211-178(동영상 보기 SOT §4.21): 사진과 같은 줄·같은 길 — 백업이 있을 때만 보인다
    a = mw._photo_restore_action(menu, videos)
    if a is not None:
        a.triggered.connect(lambda _=False, ps=list(videos): QTimer.singleShot(0, lambda: mw._photo_restore(ps)))
    act(tr("GIF 로 저장"), (lambda p=one: video_edit.ui_gif(mw, p)) if one else None, bool(one),
        tr("구간(최대 {n}초)을 움직이는 그림으로 — 본문에서 I·O 로 표시한 구간이 먼저 채워집니다.").format(n=int(video_edit.GIF_MAX_S)))
    # §4.16(261211-119) · 261211-129: 여럿 고르면 고른 동영상 모두 차례로
    # 261211-171(§4.22): 하나면 자막 만들기·관리 창(음성 인식·원문 전체 자막·추가 언어·나누기 단계), 여럿이면 차례로 인식
    act(tr("자막 만들기 ({n}개)").format(n=n) if many else tr("자막 만들기·관리"),
        (lambda ps=list(videos): video_edit.ui_make_subs_many(mw, ps)) if many else (lambda p=one: video_edit.ui_make_subs(mw, p)), True,
        (tr("말소리를 인식해 같은 이름의 자막 파일(.srt)을 만듭니다 — 이 PC 안에서만(인터넷 없음).") + "\n" + tr("고른 동영상 모두를 한 번에 하나씩 차례로 만듭니다."))
        if many else tr("음성 인식으로 자막을 만들고, 원문 전체 자막·추가 언어·나누기 단계로 고쳐 자막 파일을 저장합니다"))
    act(tr("접촉 시트 PDF 만들기"), lambda ps=list(videos): video_edit.ui_contact_sheet(mw, ps), True,
        tr("장면 {n}장을 시각과 함께 A4 한 쪽에 — 고른 동영상마다 한 쪽.").format(n=video_edit.SHEET_N))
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
    if where == "body":
        # 261211-167(동영상 보기 SOT §4.4): 본문 우클릭에서도 '고르면 바로 재생' — 환경설정과 같은 키 하나(picture.video_autoplay)
        a = act(tr("동영상을 고르면 바로 재생"), lambda: autoplay_toggle(mw), True,
                tr("끄면 포스터만 보이고, ▶ 나 Space 로 재생합니다."))
        a.setObjectName("polyvidAutoplay")
        a.setCheckable(True)
        a.setChecked(bool(mw._photo_prefs().get("video_autoplay", False)))
        from viewer import video_resume
        video_resume.add_menu(mw, act)                      # 261211-179(§4.25): 이어 보기 켬·끔, 기억 지우기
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
    # 261211-103 P7(동영상 보기 SOT §4.14): 사진 지도에 동영상 위치도 — 하나면 위치가 있을 때만
    gps_ok = True
    if one:
        doc = getattr(mw.main_view, "_doc", None) if mw.main_view else None
        vi = getattr(doc, "info", None) if doc is not None and str(getattr(doc, "path", "")) == str(one) else None
        if vi is not None:
            gps_ok = vi.lat is not None and vi.lon is not None
    act(tr('지도에서 위치 보기 ({n}장)').format(n=n) if many else tr("지도에서 위치 보기"),
        lambda ps=list(videos): mw._photo_map_show(ps), gps_ok,
        None if gps_ok else tr("이 동영상에는 위치 정보가 없습니다."))
    act(mw._kt(tr("즐겨찾기에 추가"), "fav_add_file") if one else tr("즐겨찾기에 추가"),
        (lambda p=one: mw._add_file_favorite(p)) if one else None, bool(one))
    from viewer.widgets import tag_add_dialog                   # 261211-242(태그 SOT §8.1.1): 동영상만 여럿 골라도
    tag_add_dialog.menu_line(mw, act, videos, where)
