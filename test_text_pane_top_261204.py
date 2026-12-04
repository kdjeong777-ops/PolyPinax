# -*- coding: utf-8 -*-
"""261204-32: 텍스트 창 정보 줄은 맨 아래 · 나란히 보기 두 칸 첫 줄은 같은 높이·같은 기준선 (텍스트 창 SOT §2·§11.5).

사용자 지시: "(정보 줄)은 창 하단으로 옮겨 · 텍스트창의 한글과 번역문의 창 시작 높이가 미세하게 달라. 일치시켜"
결정: 기준선 맞춤 유지(실측 — 줄 상자·기준선은 같고, 보이는 차이는 한글·영문 글자 윗선 차이).

A 정보 줄이 원문·번역 칸 아래(맨 끝), 단추 줄 바로 아래는 원문·번역 칸
B 라이트·다크·배율 0.8·1·1.5 에서 원문 칸과 번역창 첫 줄의 위(y)·높이·기준선이 같다
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8):
    for _ in range(n):
        app.processEvents(); QTest.qWait(15)


try:
    from viewer import theme
    from viewer.widgets.text_panel import TextPanel
    tp = TextPanel()
    tp.resize(900, 600); tp.show(); spin()
    rows = [{"text": "아스팔트 혼합물의 소성변형 저항성 시험", "style": "body", "rect": [72, 100, 300, 112]},
            {"text": "둘째 줄 본문입니다.", "style": "body", "rect": [72, 120, 300, 132]}]
    tp.set_page("x.pdf", 0, rows); spin()
    tp.set_translate_enabled(True); spin(20)
    tp.info.setText("p.1 · 2줄 (제목 0)"); spin()

    def top(w):
        return w.mapTo(tp, QPoint(0, 0)).y()

    # ── A ──
    chk(top(tp.info) >= top(tp.split) + tp.split.height() - 1, "A 정보 줄이 원문·번역 칸 아래",
        str((top(tp.info), top(tp.split), tp.split.height())))
    chk(top(tp.info) + tp.info.height() <= tp.height(), "A 정보 줄이 창 안(맨 끝)")
    chk(tp.bar3_widget.geometry().bottom() < top(tp.split) + 1 and top(tp.split) - tp.bar3_widget.geometry().bottom() <= 10,
        "A 단추 줄 바로 아래가 원문·번역 칸", str((tp.bar3_widget.geometry().bottom(), top(tp.split))))

    # ── B ──
    def first_line(v):
        c = QTextCursor(v.document()); c.setPosition(0)
        r = v.cursorRect(c)
        L = v.document().firstBlock().layout().lineAt(0)
        y = v.viewport().mapTo(tp, r.topLeft()).y()
        return y, r.height(), round(L.ascent(), 2)

    for mode in ("light", "dark"):
        theme.apply_app(mode); spin()
        for sc in (0.8, 1.0, 1.5):
            tp.set_view_scale(sc); spin()
            chk(tp.tr_pane.view.isVisible() and tp.edit.isVisible(), f"B 준비 {mode} {sc} — 나란히")
            a, b = first_line(tp.edit), first_line(tp.tr_pane.view)
            chk(a == b, f"B {mode} 배율 {sc} — 두 칸 첫 줄 위·높이·기준선 같음", str((a, b)))
    theme.apply_app("light"); tp.set_view_scale(1.0); spin()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("=== FAILURE (%d) ===" % len(fails) if fails else "=== ALL PASS ===")
sys.stdout.flush()
os._exit(1 if fails else 0)
