# -*- coding: utf-8 -*-
"""261211-87(스크린샷 SOT §3.1, 사용자 지시): 캡처 '사용자 크기' — 영어 화면 이름·설정 안 한 2~5 숨김.

실제 `MainWindow` 의 캡처 ▾ 메뉴(`_rebuild_capture_menu`)·복원(`_restore_capture_prefs`)·저장(`_build_settings_payload`)으로(시험 설정 폴더):
U1. 옛 판이 저장한 한글 기본 이름('사용자 크기1'·'사용자1')이 영어 화면에서 영어로 보인다(종전: 저장된 한글 그대로)
U2. 다섯이 모두 기본값(설정 안 함)이면 ▾ 메뉴에 사용자 크기는 하나(1)만
U3. 3번만 바꾸면(크기 또는 이름) 1 과 3 이 보인다 — 바꾼 것은 그 번호로
U4. 기본 이름은 설정 파일에 언어 글자로 남기지 않는다(빈 이름 — 언어를 바꿔도 따라감), 사용자가 지은 이름은 그대로
U5. 지금 고른 모드가 숨는 번호면(설정 파일에서 user3) 그 번호는 보인다 — 체크 표시가 사라지지 않게
U6. 한국어 화면에서도 U2 와 같다(사용자 크기1 만), 이름은 '사용자 크기1'
"""
import os, sys, re, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                                  # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_user_size_%d" % os.getpid())
import modal_guard                                                       # §14.7.2-6
modal_guard.install(echo=False)
from viewer import i18n
fails = []
HANGUL = re.compile(r"[가-힣]")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def user_labels(mw):
    """▾ 메뉴에서 보이는 모드 항목 가운데 전체·영역·스크롤을 뺀 것(= 사용자 크기)."""
    dd = mw._cap_btns[0]
    mw._rebuild_capture_menu(dd)
    fixed = {i18n.tr("전체"), i18n.tr("영역 캡처"), i18n.tr("스크롤 캡처")}
    return [a.text() for a in dd.menu().actions()
            if a.isCheckable() and a.isVisible() and a.text() not in fixed]


def sizes(names, w=None):
    out = [{"name": n, "w": 300, "h": 200} for n in names]
    for i, ww in (w or {}).items():
        out[i]["w"] = ww
    return out


OLD_KO = ["사용자 크기%d" % k for k in range(1, 6)]
OLD_KO2 = ["사용자%d" % k for k in range(1, 6)]
mw = None
try:
    i18n.install(None, code="en")
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); spin(0.4)

    # U1·U2 — 옛 한글 기본 이름 두 갈래
    for names in (OLD_KO, OLD_KO2):
        mw._cap_mode = "region"
        mw._restore_capture_prefs({"capture_sizes": sizes(names), "capture_mode": "region"})
        labs = user_labels(mw)
        chk(labs and not any(HANGUL.search(t) for t in labs), "U1 영어 화면에 한글 사용자 크기 이름이 없다(%s)" % names[0], labs)
        chk(len(labs) == 1, "U2 모두 기본값이면 사용자 크기는 하나만(%s)" % names[0], labs)

    # U3 — 3번만 크기를 바꿈
    mw._restore_capture_prefs({"capture_sizes": sizes(OLD_KO, w={2: 640}), "capture_mode": "region"})
    labs = user_labels(mw)
    chk(len(labs) == 2 and labs[1].endswith("3"), "U3 3번만 바꾸면 1·3 이 보인다", labs)
    nm = sizes(OLD_KO); nm[3]["name"] = "Wide"
    mw._restore_capture_prefs({"capture_sizes": nm, "capture_mode": "region"})
    labs = user_labels(mw)
    chk(labs[-1:] == ["Wide"] and len(labs) == 2, "U3 이름만 바꿔도 보인다(4번 'Wide')", labs)

    # U4 — 저장
    pay = mw._build_settings_payload().get("capture_sizes") or []
    chk([s.get("name") for s in pay] == ["", "", "", "Wide", ""], "U4 기본 이름은 빈 칸으로, 지은 이름은 그대로 저장",
        [s.get("name") for s in pay])

    # U5 — 지금 모드가 숨는 번호
    mw._restore_capture_prefs({"capture_sizes": sizes(OLD_KO), "capture_mode": "user2"})
    labs = user_labels(mw)
    chk(len(labs) == 2 and labs[1].endswith("3"), "U5 고른 모드(user2 = 3번)는 숨기지 않는다", labs)
    mw._cap_mode = "region"

    # U6 — 한국어 화면(tr 은 부를 때 언어를 읽는다 — 같은 창에서 메뉴를 다시 만든다)
    i18n.install(None, code="ko")
    mw._restore_capture_prefs({"capture_sizes": sizes(OLD_KO2), "capture_mode": "region"})
    labs = user_labels(mw)
    chk(labs == ["사용자 크기1"], "U6 한국어 화면 — '사용자 크기1' 하나만", labs)
finally:
    if mw is not None:
        mw.close()                   # deleteLater 로 창을 지우면 끝 종료 코드가 흔들렸다(127) — 다른 검사처럼 닫기만

print("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)    # 검사 작성 SOT — Qt teardown 함정
