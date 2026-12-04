# -*- coding: utf-8 -*-
"""261204-33: 원문 칸·번역창 우클릭에 보기 항목 (텍스트 창 SOT §11.5 '우클릭으로 바꾸기').

사용자 지시: "옵션에서 병렬일 경우 마우스가 원문에 있으면 원문만 보기, 번역문에 있으면 번역문만 보기 항목 추가.
* 만일 원문/번역문 중 하나만 보는 상태에서는 '병렬보기' 항목 추가"

실제 우클릭(QContextMenuEvent 를 칸 viewport 로 보냄) → 떠 있는 메뉴에서 항목을 고른다.
A 나란히 — 원문 칸 우클릭: '원문만 보기' 있고 '번역문만 보기'·'병렬 보기' 없음 → 고르면 원문만(번역 끔, 기억한 보기는 나란히 그대로)
B 원문만 — 원문 칸 우클릭: '병렬 보기' → 고르면 나란히(번역 켬)
C 나란히 — 번역창 우클릭: '번역문만 보기' → 번역만(▾ '번역만' 체크, 원문 칸 숨김)
D 번역만 — 번역창 우클릭: '병렬 보기' → 나란히(▾ '나란히' 체크)
E [번역 ▾] 단추가 숨겨져 있으면 보기 항목 없음, 하이라이트 항목은 그대로
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, QPoint, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []

V_SRC, V_TR, V_SIDE = "원문만 보기", "번역문만 보기", "병렬 보기"


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8):
    for _ in range(n):
        app.processEvents(); QTest.qWait(15)


def right_click(view):
    """칸 viewport 에 실제 우클릭 이벤트 → 떠 있는 메뉴(QMenu)를 돌려준다."""
    vp = view.viewport()
    pos = QPoint(20, 10)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos))
    QApplication.sendEvent(vp, ev)
    spin(4)
    m = QApplication.activePopupWidget()
    if not isinstance(m, QMenu):
        m = next((w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and w.isVisible()), None)
    return m


def texts(m):
    return [a.text().split("\t")[0] for a in m.actions() if not a.isSeparator()] if m else []


def pick(m, label):
    a = next((a for a in m.actions() if a.text() == label), None) if m else None
    if a is None:
        return False
    a.trigger(); m.close(); spin(10)     # 메뉴는 닫히면 지워진다(WA_DeleteOnClose) — 고른 뒤 닫는다(실제 클릭 순서)
    return True


try:
    from viewer.widgets.text_panel import TextPanel
    tp = TextPanel()
    tp.resize(900, 600); tp.show(); spin()
    rows = [{"text": "Body line one.", "style": "body", "rect": [72, 100, 300, 112]},
            {"text": "Body line two.", "style": "body", "rect": [72, 120, 300, 132]}]
    tp.set_page("x.pdf", 0, rows); spin()
    tp._pick_translate_mode("side"); spin(20)
    chk(tp._side_by_side() and tp.tr_pane.isVisible(), "준비 — 나란히")

    # ── A ──
    m = right_click(tp.edit)
    t = texts(m)
    chk(V_SRC in t and V_TR not in t and V_SIDE not in t, "A 나란히·원문 칸 — '원문만 보기' 하나", str(t))
    chk("하이라이트" in t, "A 하이라이트 항목은 그대로", str(t))
    chk(pick(m, V_SRC), "A '원문만 보기' 고름")
    chk(not tp.btn_tr.isChecked() and not tp.tr_pane.isVisible() and tp.edit.isVisible(), "A → 원문만(번역 끔)")
    chk(tp.translate_mode() == "side", "A 기억한 보기는 나란히 그대로", tp.translate_mode())

    # ── B ──
    m = right_click(tp.edit)
    t = texts(m)
    chk(t.count(V_SIDE) == 1 and V_SRC not in t and V_TR not in t, "B 원문만 — '병렬 보기'", str(t))
    chk(pick(m, V_SIDE), "B '병렬 보기' 고름")
    chk(tp.btn_tr.isChecked() and tp._side_by_side() and tp.tr_pane.isVisible() and tp.edit.isVisible(), "B → 나란히(번역 켬)")

    # ── C ──
    m = right_click(tp.tr_pane.view)
    t = texts(m)
    chk(V_TR in t and V_SRC not in t and V_SIDE not in t, "C 나란히·번역창 — '번역문만 보기' 하나", str(t))
    chk(pick(m, V_TR), "C '번역문만 보기' 고름")
    chk(tp.btn_tr.isChecked() and tp.translate_mode() == "only" and not tp.edit.isVisible() and tp.tr_pane.isVisible(),
        "C → 번역만(원문 칸 숨김)")
    chk(tp._tr_actions["only"].isChecked(), "C ▾ '번역만' 체크")

    # ── D ──
    m = right_click(tp.tr_pane.view)
    t = texts(m)
    chk(t.count(V_SIDE) == 1 and V_SRC not in t and V_TR not in t, "D 번역만 — '병렬 보기'", str(t))
    chk(pick(m, V_SIDE), "D '병렬 보기' 고름")
    chk(tp._side_by_side() and tp.edit.isVisible() and tp.tr_pane.isVisible() and tp._tr_actions["side"].isChecked(),
        "D → 나란히(▾ '나란히' 체크)")

    # ── E ──
    tp.btn_tr.setVisible(False); spin()
    m = right_click(tp.edit)
    t = texts(m)
    chk(not any(x in t for x in (V_SRC, V_TR, V_SIDE)) and "하이라이트" in t, "E [번역] 숨김 — 보기 항목 없음", str(t))
    if m:
        m.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("=== FAILURE (%d) ===" % len(fails) if fails else "=== ALL PASS ===")
sys.stdout.flush()
os._exit(1 if fails else 0)
