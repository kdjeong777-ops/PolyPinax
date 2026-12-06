# -*- coding: utf-8 -*-
"""261204-30: 텍스트 창 [Word 저장 ▾] 은 번역 ▾ 와 같은 분할 단추 (텍스트 창 SOT §2 표, 디자인 SOT §4.5).

사용자 보고: "워드 저장의 +와 풀다운 의미의 삼각형이 겹쳐서 보기 힘들어 왼쪽의 아이콘처럼 별도의 칸으로 풀다운을 구성해"
(종전: InstantPopup — Qt 가 작은 ▾ 를 그림 오른쪽 아래(docx_add 의 ✚ 배지 자리)에 그렸다.)

A 라이트·다크 모두 — Word 저장·번역 단추가 MenuButtonPopup(▾ 가 따로 칸), 그림만, 그림 있음
B ▾ 칸이 그림 자리와 겹치지 않는다(스타일이 계산한 칸으로)
C 본체를 누르면 메뉴 없이 '현재 쪽' 저장 요청 하나
D ▾ 메뉴는 현재 쪽·쪽 범위·문서 전체 — 고르면 그 범위로
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, Qt, QPoint, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QToolButton, QStyle, QStyleOptionToolButton, QMenu
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=6):
    for _ in range(n):
        app.processEvents(); QTest.qWait(15)


def menu_rect(b):
    opt = QStyleOptionToolButton()
    b.initStyleOption(opt)
    st = b.style()
    return (st.subControlRect(QStyle.ComplexControl.CC_ToolButton, opt, QStyle.SubControl.SC_ToolButtonMenu, b),
            st.subControlRect(QStyle.ComplexControl.CC_ToolButton, opt, QStyle.SubControl.SC_ToolButton, b))


try:
    from viewer import theme
    from viewer.widgets.text_panel import TextPanel
    tp = TextPanel()
    tp.resize(900, 600); tp.show(); spin()
    MBP = QToolButton.ToolButtonPopupMode.MenuButtonPopup
    for mode in ("light", "dark"):
        theme.apply_app(mode); spin()
        for name, b in (("Word 저장", tp.btn_word), ("번역", tp.btn_tr)):
            chk(b.popupMode() == MBP, f"A {mode} {name} 단추는 분할 단추(▾ 따로 칸)", str(b.popupMode()))
            chk(b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly and not b.icon().isNull(),
                f"A {mode} {name} 그림만·그림 있음", str((b.toolButtonStyle(), b.icon().isNull())))
        mr, br = menu_rect(tp.btn_word)
        icon_w = tp.btn_word.iconSize().width()
        chk(mr.width() > 0 and br.right() < mr.left(), f"B {mode} ▾ 칸이 본체 칸 오른쪽에 따로", str((br, mr)))
        chk(br.width() >= icon_w, f"B {mode} 본체 칸에 그림이 다 든다(▾ 와 겹치지 않음)", str((br, icon_w)))
        chk(abs(tp.btn_word.width() - tp.btn_tr.width()) <= 2, f"B {mode} Word 저장·번역 단추 폭이 같다",
            str((tp.btn_word.width(), tp.btn_tr.width())))
    theme.apply_app("light"); spin()

    got = []
    tp.exportWordRequested.connect(lambda k: got.append(k))
    mr, br = menu_rect(tp.btn_word)
    shown = []
    QTimer.singleShot(300, lambda: (shown.append(QApplication.activePopupWidget()),
                                    QApplication.activePopupWidget() and QApplication.activePopupWidget().close()))
    QTest.mouseClick(tp.btn_word, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, br.center()); spin(30)
    chk(got == ["page"] and not [w for w in shown if w], "C 본체를 누르면 메뉴 없이 '현재 쪽' 저장", str((got, shown)))

    acts = [a.text() for a in tp.btn_word.menu().actions()]
    chk(acts == ["현재 쪽", "쪽 범위", "문서 전체"], "D ▾ 메뉴 = 현재 쪽·쪽 범위·문서 전체(끝 '…' 없음, 261205-43)", str(acts))
    got.clear()
    picked = []

    def pick_all():
        mn = QApplication.activePopupWidget()
        if isinstance(mn, QMenu):
            for a in mn.actions():
                if a.text() == "문서 전체":
                    picked.append(1)
                    a.trigger()
            mn.close()
    QTimer.singleShot(200, pick_all)
    QTest.mouseClick(tp.btn_word, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, mr.center()); spin(30)
    chk(picked and got == ["all"], "D ▾ 칸을 누르면 메뉴 — '문서 전체' 를 고르면 그 범위", str((picked, got)))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("=== FAILURE (%d) ===" % len(fails) if fails else "=== ALL PASS ===")
sys.stdout.flush(); os._exit(1 if fails else 0)
