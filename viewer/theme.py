"""전역 테마 상태(다크/라이트) — 위젯·픽스맵 렌더가 색을 맞추도록 공유 (260606-14)."""
from __future__ import annotations

_DARK = False
_APP_STYLE = None        # apply_app 이 앱에 건 키캡 Fusion 스타일(261130-7 — 같은 것이 걸려 있으면 다시 걸지 않는다)


def set_dark(on: bool) -> None:
    global _DARK
    _DARK = bool(on)


def is_dark() -> bool:
    return _DARK


LINK_BLUE = "#1565c0"        # 261205-32(디자인 SOT §2.5 하이퍼링크 파랑): 코드가 쓰는 링크 파랑 값은 이 한 곳
LINK_BLUE_ON_DARK = "#5aa0f0"  # 261205-33(디자인 SOT §2.5·§2.26): 바탕색 검은색(`dark`) 위 링크 파랑(색 아이콘 다크 파랑과 같은 값)
ERROR_RED = "#c0392b"          # 261211-80 덧(디자인 SOT §2.5 '오류 글자', K44): 창 안 오류·경고 한 줄 글자 — 밝은 테마
ERROR_RED_ON_DARK = "#e05545"  # 같은 것의 다크 짝(색 아이콘 정지 ■ 다크 값과 같다)
# 261211-111·-113(디자인 SOT §2.5 '동영상 조작 줄'): 영상 위 검은 띠 — 테마와 상관없이 같다(본문 polyvidBar·슬라이드쇼 presVideoBar·링크 겹 공용)
MEDIA_ACCENT = "#1e88e5"      # 탐색바 지난 쪽·눌린 단추
MEDIA_TRACK = "#555555"       # 탐색바 홈
MEDIA_HOVER = "#4a4a4a"       # 단추 가리킴
MEDIA_BAR_BG = "rgba(18,18,22,0.86)"   # 261211-145 C12: 띠 바탕(반투명 검정)
MEDIA_BTN = "#333333"         # 단추 바탕
MEDIA_FG = "#ffffff"          # 단추 글자·탐색바 손잡이
MEDIA_LABEL = "#eeeeee"       # 시각 등 글
SWATCH_BORDER = "#808080"     # 261211-152: 메뉴 색 견본 테두리 — 밝은·다크 메뉴 바탕 모두에서 흰 견본이 보이게(중간 회색)
SWATCH_CHECK = "#202020"      # 261211-152: 견본 안 체크 — 견본 색(자막 줄 색)은 모두 밝아 짙은 체크가 보인다


def media_bar_css(obj_name: str) -> str:
    """동영상 조작 줄 스타일 글 한 곳(261211-145 C12 — 종전 본문 `polyvidBar`·슬라이드쇼 `presVideoBar` 가 따로 적어 어긋났다)."""
    return ("#%s{background:%s;border-radius:6px;}"
            "QPushButton{background:%s;color:%s;border:none;border-radius:4px;min-width:30px;min-height:26px;padding:0 6px;}"
            "QPushButton:hover{background:%s;}QPushButton:checked{background:%s;}"
            "QLabel{color:%s;}"
            "QAbstractSpinBox{background:#222;color:%s;border:1px solid %s;border-radius:3px;padding:1px 4px;}") % (
        obj_name, MEDIA_BAR_BG, MEDIA_BTN, MEDIA_FG, MEDIA_HOVER, MEDIA_ACCENT, MEDIA_LABEL, MEDIA_FG, MEDIA_TRACK)


def media_seek_css() -> str:
    """동영상 탐색바 스타일 글 한 곳(본문·슬라이드쇼)."""
    return ("QSlider::groove:horizontal{height:6px;background:%s;border-radius:3px;}"
            "QSlider::sub-page:horizontal{background:%s;border-radius:3px;}"
            "QSlider::handle:horizontal{background:%s;width:12px;margin:-4px 0;border-radius:6px;}") % (MEDIA_TRACK, MEDIA_ACCENT, MEDIA_FG)


def error_color(dark=None) -> str:
    """지금 테마(또는 `dark`)의 오류 글자 색."""
    return ERROR_RED_ON_DARK if (is_dark() if dark is None else dark) else ERROR_RED


def error_label_style(dark=None) -> str:
    """오류 한 줄 라벨의 스타일 글 — `QLabel.setStyleSheet` 에 그대로."""
    return "color:%s;" % error_color(dark)


PRES_PANEL_BG = "#2b2b2b"      # 261205-42(디자인 SOT §2.5 발표 썸네일 패널 배경): 발표 썸네일·우측 패널 바탕(테마 무관)


def rgba(hex_color: str, alpha: float) -> str:
    """261205-42: 토큰 색의 반투명 꼴 — 스타일시트 `rgba(r,g,b,a)` 글(값 사본을 쓰지 않게)."""
    h = str(hex_color).lstrip("#")
    return "rgba(%d,%d,%d,%s)" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), ("%g" % float(alpha)))

THEME_MODES = ("auto", "light", "dark")       # 설정 파일 preferences.theme 값(본 뷰어·명함 환경설정 같은 키)

_MODE = "auto"           # 마지막으로 apply_app 에 넘긴 값 — Windows 모드 바뀜은 '자동' 일 때만 따른다(261207-21)
_APPLYING = False        # apply_app 이 고정을 푸는 동안 — 그때 오는 colorSchemeChanged 는 자기가 낸 것
_FOLLOWERS = []          # follow_system 으로 건 (주인 QObject, 함수)
_FOLLOW_HOOKED = False


def _system_dark() -> bool:
    """Windows 앱 모드가 다크인가(디자인 SOT §2.1 '자동', 261207-21). '밝게'·'다크' 가 건 setColorScheme 고정을 먼저 푼다 —
    고정한 채 읽으면 Windows 가 아니라 그 값이 나온다. 검사가 가짜 시스템 모드를 넣는 자리."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt as _Qt
    app = QApplication.instance()
    if app is None:
        return False
    h = app.styleHints()
    try:
        h.unsetColorScheme()                 # Qt 6.8+
    except Exception:
        pass
    try:
        return h.colorScheme() == _Qt.ColorScheme.Dark
    except Exception:
        return False


def _on_scheme_changed(*_a) -> None:
    global _APPLYING
    if _APPLYING or _MODE != "auto":
        return
    _APPLYING = True
    try:
        same = (_system_dark() == _DARK)
    finally:
        _APPLYING = False
    if same:
        return
    try:
        from PyQt6 import sip
    except Exception:
        sip = None
    alive = []
    for owner, fn in list(_FOLLOWERS):
        if owner is not None and sip is not None and sip.isdeleted(owner):
            continue
        alive.append((owner, fn))
    _FOLLOWERS[:] = alive
    if not alive:
        apply_app("auto", repolish=True)
        return
    for _owner, fn in alive:
        try:
            fn()
        except Exception:
            pass


def follow_system(owner=None, fn=None) -> None:
    """'자동' 일 때 Windows 앱 모드가 바뀌면 곧바로 다시 칠한다(디자인 SOT §2.1, 261207-21).
    `fn` = 다시 칠하는 함수(본 뷰어 `lambda: mw.apply_theme("auto")`), 없으면 `apply_app("auto", repolish=True)`(PolyCardex).
    여러 번 불러도 신호는 한 번만 잇는다."""
    global _FOLLOW_HOOKED
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    if fn is not None and not any(o is owner and f is fn for o, f in _FOLLOWERS):
        if owner is not None:
            _FOLLOWERS[:] = [(o, f) for o, f in _FOLLOWERS if o is not owner]   # 주인 하나에 함수 하나
        _FOLLOWERS.append((owner, fn))
    if not _FOLLOW_HOOKED:
        try:
            app.styleHints().colorSchemeChanged.connect(_on_scheme_changed)
            _FOLLOW_HOOKED = True
        except Exception:
            pass


def apply_app(mode: str, repolish: bool = False) -> bool:
    """앱 전체 테마 한 곳(디자인 SOT §2.1·§4.1, 261128-29) — light/dark/auto(시스템). Fusion+팔레트, set_dark. 반환 = 다크 여부.
    본 뷰어 `MainWindow.apply_theme` 이 부른 뒤 자기 위젯을 다시 칠하고, PolyCardex(`--bizcard`)는 창을 만들기 전에 부른다.
    repolish = 모든 위젯 다시 폴리시·그리기(본 뷰어 밖에서 창이 떠 있을 때 바꾸면)."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QPalette, QColor
    from PyQt6.QtCore import Qt as _Qt
    app = QApplication.instance()
    if app is None:
        return _DARK
    global _MODE, _APPLYING
    mode = (mode or "auto").lower()
    _MODE = mode
    auto = (mode == "auto")
    if auto:
        # 261207-21(디자인 SOT §2.1 함정): '밝게'·'다크' 가 setColorScheme 으로 고정한 값을 읽지 않게 고정을 푼 뒤 Windows 앱 모드를 읽는다
        _APPLYING = True
        try:
            dark = _system_dark()
        finally:
            _APPLYING = False
    else:
        dark = (mode == "dark")
    set_dark(dark)
    from viewer.widgets.keycaps import app_style as _keycap_style   # 261107-4(디자인 SOT §2.9.2): 메뉴 단축키 칸은 키캡 그림
    # 261115-2 덧붙임(디자인 SOT §4.1 함정): setStyle 은 위젯 목록을 복사해 둔 채 위젯마다 polish·StyleChange 를 보낸다 —
    #   그 사이 파이썬 GC 가 순환 참조로 남은 부모 없는 위젯을 지우면 끊어진 포인터를 만져 0xC0000005. 모아 지운 뒤 GC 를 멈추고 바꾼다.
    # 261130-7(디자인 SOT §4.1): 스타일은 **처음 한 번만** 바꾼다 — 키캡·스크롤 화살표 스타일은 그릴 때 `is_dark()` 를 읽어
    #   테마마다 새로 만들 까닭이 없다. 종전엔 바꿀 때마다 새 스타일 + 전체 GC + 모든 위젯 polish·StyleChange 로 한 번에
    #   0.4초(색인 중)를 썼다. 다시 칠하는 신호는 아래 setPalette 의 PaletteChange 하나(bind_theme_refresh 도 그것을 받는다).
    global _APP_STYLE
    if _APP_STYLE is None or app.style() is not _APP_STYLE:
        import gc as _gc
        _style = _keycap_style("Fusion")
        _gc_on = _gc.isenabled()
        _gc.collect()
        _gc.disable()
        try:
            app.setStyle(_style)
        finally:
            if _gc_on:
                _gc.enable()
        _APP_STYLE = _style
    # 261211-60(디자인 SOT §4.1 함정): 팔레트 바뀜 배달도 setStyle 과 같다 — Qt 가 위젯 목록을 복사해 둔 채 위젯마다 PaletteChange 를
    #   보내는 사이 파이썬 changeEvent 가 돌다 GC 가 순환 참조로 남은 부모 없는 위젯을 지우면 끊어진 포인터를 만져 0xC0000005
    #   (test_theme_setstyle_gc_261115 가 beta.1 사본에서도 6번 중 2번 잡음). 배달하는 동안만 GC 를 멈춘다 — 전체 GC(collect)는
    #   부르지 않는다(261130-7 속도, 멈춘 사이 쌓인 것은 켠 뒤 문턱에서 평소대로 거둔다).
    import gc as _gc_p
    _gc_p_on = _gc_p.isenabled()
    _gc_p.disable()
    try:
        if not dark:
            # 260618-16: Qt6.5+ 에서 시스템이 다크면 standardPalette() 가 다크를 반환 →
            #   '밝게'를 골라도 대부분 검게 보이던 문제. 라이트는 **명시적 라이트 팔레트** 강제.
            if not auto:                     # 261207-21: '자동' 은 고정하지 않는다 — 고정하면 Windows 모드 바뀜을 못 듣는다
                try:
                    app.styleHints().setColorScheme(_Qt.ColorScheme.Light)   # Qt6.8+(있으면)
                except Exception:
                    pass
            lp = QPalette()
            win = QColor(240, 240, 240); base = QColor(255, 255, 255)
            txt = QColor(26, 26, 26); hl = QColor(38, 110, 200)
            lp.setColor(QPalette.ColorRole.Window, win)
            lp.setColor(QPalette.ColorRole.WindowText, txt)
            lp.setColor(QPalette.ColorRole.Base, base)
            lp.setColor(QPalette.ColorRole.AlternateBase, QColor(245, 245, 245))
            lp.setColor(QPalette.ColorRole.Text, txt)
            lp.setColor(QPalette.ColorRole.Button, win)
            lp.setColor(QPalette.ColorRole.ButtonText, txt)
            lp.setColor(QPalette.ColorRole.ToolTipBase, QColor(255, 255, 225))
            lp.setColor(QPalette.ColorRole.ToolTipText, txt)
            lp.setColor(QPalette.ColorRole.PlaceholderText, QColor(120, 120, 120))
            lp.setColor(QPalette.ColorRole.Highlight, hl)
            lp.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
            lp.setColor(QPalette.ColorRole.Link, QColor(20, 90, 200))
            dis = QColor(150, 150, 150)
            for r in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
                lp.setColor(QPalette.ColorGroup.Disabled, r, dis)
            app.setPalette(lp)
            app.setStyleSheet("")
        else:
            if not auto:
                try:
                    app.styleHints().setColorScheme(_Qt.ColorScheme.Dark)
                except Exception:
                    pass
            p = QPalette()
            bg = QColor(45, 45, 48); base = QColor(30, 30, 32)
            txt = QColor(230, 230, 230); hl = QColor(38, 110, 200)
            p.setColor(QPalette.ColorRole.Window, bg)
            p.setColor(QPalette.ColorRole.WindowText, txt)
            p.setColor(QPalette.ColorRole.Base, base)
            p.setColor(QPalette.ColorRole.AlternateBase, bg)
            p.setColor(QPalette.ColorRole.Text, txt)
            p.setColor(QPalette.ColorRole.Button, bg)
            p.setColor(QPalette.ColorRole.ButtonText, txt)
            p.setColor(QPalette.ColorRole.ToolTipBase, base)
            p.setColor(QPalette.ColorRole.ToolTipText, txt)
            # 261011-6(디자인 SOT §2.5): 안내 글자 — 빠져 있어 Qt 기본값(바탕과 거의 같은 색)이 들어가 안 보였다
            p.setColor(QPalette.ColorRole.PlaceholderText, QColor(150, 150, 150))
            p.setColor(QPalette.ColorRole.Highlight, hl)
            p.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
            p.setColor(QPalette.ColorRole.Link, QColor(90, 160, 255))
            dis = QColor(130, 130, 130)
            for r in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
                p.setColor(QPalette.ColorGroup.Disabled, r, dis)
            app.setPalette(p)
        # 261130-7: 팔레트 바뀜(ApplicationPaletteChange → 위젯마다 PaletteChange)은 Qt 가 **미뤄 보낸다** — 종전엔 setStyle 의
        #   StyleChange 가 이 함수 안에서 다시 칠하기를 돌렸다. 스타일을 다시 걸지 않으므로 여기서 바로 배달해, 이 함수가 끝나면
        #   (숨은·아직 띄우지 않은 창까지) 다시 칠해져 있다는 종전 약속을 지킨다(뒤이은 `_apply_theme_widgets`·검사가 그것에 기댄다).
        from PyQt6.QtCore import QCoreApplication as _QCA, QEvent as _QEvent
        _QCA.sendPostedEvents(None, _QEvent.Type.ApplicationPaletteChange)
        if repolish:                                    # 260611-10 과 같은 까닭 — 팔레트만으론 일부 위젯이 옛 색으로 남는다
            for w in app.allWidgets():
                try:
                    st = w.style()
                    st.unpolish(w)
                    st.polish(w)
                    w.update()
                except Exception:
                    pass
    finally:
        if _gc_p_on:
            _gc_p.enable()
    return dark


# 디자인 SOT §2.8.8 '현재 줄 색' (261204-48, 사용자 결정 '나 파랑 톤') — 지금 보는 줄을 본문·텍스트 창·번역창이 같은 파랑으로.
#   키 = 바탕이 어두운가. 본문 종이는 늘 흰색이라 False 값. RGBA.
CUR_LINE = {False: (38, 110, 200, 40), True: (24, 69, 125, 255)}


def cur_line_qcolor(dark: bool):
    from PyQt6.QtGui import QColor
    return QColor(*CUR_LINE[bool(dark)])


def close_button_style() -> str:
    """닫기(✕) 단추 스타일 한 곳(디자인 SOT §2.7, 261204-45) — 법령·건설기준·특허 창 제목줄.
    다크 = 바탕 투명 + 흰 ✕, 테두리 없음(261204-45 후속, 사용자 지시 '바깥 테두리를 없애' — 투명 테로 자리만 지켜 hover 때 크기가 그대로),
    라이트 = 연회색 박스 + 빨간 ✕, hover 는 두 테마 모두 빨강 바탕 + 흰 ✕."""
    hover = "QPushButton:hover{background:#e81123;color:#fff;border-color:#e81123;}"
    if _DARK:
        return ("QPushButton{color:#ffffff;font-weight:bold;border:1px solid transparent;"
                "border-radius:5px;background:transparent;}" + hover)
    return ("QPushButton{color:#d11;font-weight:bold;border:1px solid #c0c0c0;"
            "border-radius:5px;background:#f2f2f2;}" + hover)


CLOSE_BTN_W = 34          # 닫기 단추 폭(px). 높이는 옆 단추(`match`)와 같게 — 261204-45 후속(종전 28 고정이라 옆 단추보다 컸다)


def bind_close_button(btn, host, match=None) -> None:
    """`btn` 에 닫기 단추 스타일을 걸고 테마가 바뀔 때마다 다시 건다(icons.bind_theme_refresh).
    바뀜은 `host`(단추를 담은 창)에서 받는다 — 스타일 글을 단 단추 자신에는 앱 팔레트 바뀜이 오지 않는다(실측).
    `match` 를 주면 높이를 그 단추(제목줄 [전체화면])의 **실제 높이**에 맞춘다 — 그 단추 크기가 바뀔 때마다(아이콘이 나중에 붙어
    높이가 바뀐다, 실측 20 → 24) 따라간다."""
    from viewer.widgets.icons import bind_theme_refresh
    bind_theme_refresh(host, lambda: btn.setStyleSheet(close_button_style()))
    btn.setFixedWidth(CLOSE_BTN_W)
    if match is None:
        return
    from PyQt6.QtCore import QObject, QEvent

    class _SameHeight(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.Resize and btn.height() != obj.height():
                btn.setFixedHeight(max(16, obj.height()))
            return False

    f = _SameHeight(match)
    match.installEventFilter(f)
    match._close_height_filter = f
    btn.setFixedHeight(max(16, match.sizeHint().height()))


# 디자인 SOT §2.5 '태그 켜짐' — `#` 거르기 단추(주 창 파일 목록·명함찾기, §2.7) 켜졌을 때 (바탕, 글자). 키 = 다크 여부
TAG_ACTIVE = {False: ("#e3efff", "#1456c4"), True: ("#1456c4", "#ffffff")}


def tag_button_style(active: bool) -> str:
    """`#` 거르기 단추 스타일 — 켜지면 테마별 바탕·글자 한 쌍 + 굵게, 꺼지면 테마 기본(빈 글)."""
    if not active:
        return ""
    bg, fg = TAG_ACTIVE[bool(_DARK)]
    return "QPushButton{background:%s;color:%s;font-weight:bold;}" % (bg, fg)
