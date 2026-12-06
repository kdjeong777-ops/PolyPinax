# -*- coding: utf-8 -*-
"""261205-42(점검 261205-39 M7): 새 쪽 자리 잡기(맨 위·끝에 붙어 있기)는 한 곳 — `wheel_pager.ScrollLander` (텍스트 창 SOT §4.1).

  L1 텍스트 창 원문 칸: 앞 쪽 끝으로 넘어온 뒤 글 배치가 **늦게** 길어져도 끝에 붙어 있고, 사람이 굴리면 놓는다
  L2 번역창: 끝에 붙은 채 번역 줄이 채워져 길어져도 끝, 누르면 놓는다
  L3 발표 우측 패널: 텍스트 칸 끝에 붙어 있다가 휠로 놓고, 번역 칸은 번역창의 자리 잡기(`tr_pane.land`)를 그대로 쓴다
  L4 세 곳 모두 같은 도우미(`ScrollLander`)를 스크롤 막대에 붙였다
**수정 전 코드로 실패**(L1 — 종전 원문 칸은 한 박자 뒤 한 번만 끝으로, L3 번역 칸 — 패널이 따로 잡음, L4 — 도우미 없음).
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent, QTextCursor
from PyQt6.QtWidgets import QApplication, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard                       # 검사 작성 SOT §14.7.2 의 6
modal_guard.install(label=lambda: "자리 잡기 한 곳", echo=False)
QCoreApplication.setApplicationName("polypdf_landshared261205_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


def spin(sec=0.15):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def grow(view, n=25):
    """글 배치가 늦게 길어진 꼴 — 문서 끝에 줄을 더한다(막대 범위가 는다)."""
    c = QTextCursor(view.document())
    c.movePosition(QTextCursor.MoveOperation.End)
    c.insertText("".join("\nlate line %02d" % k for k in range(n)))
    app.processEvents()


def wheel(view, dy):
    vp = view.viewport()
    at = QPoint(20, 20)
    ev = QWheelEvent(QPointF(at), QPointF(vp.mapToGlobal(at)), QPoint(0, 0), QPoint(0, dy),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(vp, ev)
    app.processEvents()


LINES = ["line %02d of the page text" % k for k in range(40)]
try:
    from viewer.widgets.wheel_pager import ScrollLander
except Exception as e:
    ScrollLander = None
    chk(False, "L4 공용 도우미 wheel_pager.ScrollLander", repr(e))

# L1 텍스트 창 원문 칸
from viewer.widgets.text_panel import TextPanel
import fitz, test_fixtures as fx
from viewer import text_extract2 as tx
_pdf = fx.text_pdf()
_d = fitz.open(str(_pdf)); _r = tx.page_lines(_d, str(_pdf), 0, join_lines=False); _d.close()
rows = [dict(_r[k % len(_r)], text="row %02d of the page text" % k) for k in range(40)]
tp = TextPanel(); tp.resize(320, 300); tp.show(); spin()
tp.btn_tr.setChecked(False); spin()
tp.set_page(str(_pdf), 0, rows); spin()
sb = tp.edit.verticalScrollBar()
tp._apply_land("end"); spin(0.1)
# 원문 칸은 줄 = 블록이라 글을 더하지 않는다 — 폭이 좁아져 줄 바꿈이 늘어난 꼴(글 배치가 늦게 끝남)로 범위를 늘린다
m0 = sb.maximum()
tp.resize(240, 300); spin(0.1)
chk(sb.maximum() > m0 and sb.value() == sb.maximum(), "L1 늦게 길어져도 원문 칸 끝에 붙어 있음", str((m0, sb.value(), sb.maximum())))
wheel(tp.edit, 120); spin(0.4)
m1 = sb.maximum()
tp.resize(180, 300); spin(0.1)
chk(sb.maximum() > m1 and sb.value() < sb.maximum(), "L1 사람이 굴린 뒤에는 따라가지 않음", str((m1, sb.value(), sb.maximum())))
if ScrollLander is not None:
    chk(isinstance(getattr(tp, "_lander", None), ScrollLander), "L4 텍스트 창이 ScrollLander 를 씀")

# L2 번역창
from viewer.widgets.translate_pane import TranslatePane
tr = tp.tr_pane
tr.show(); tr.resize(320, 300)
tr.view.setPlainText("\n".join(LINES)); spin()
sb2 = tr.view.verticalScrollBar()
tr.land("end"); spin(0.05)
grow(tr.view); spin(0.1)
chk(sb2.maximum() > 0 and sb2.value() == sb2.maximum(), "L2 번역창 끝에 붙은 채 길어져도 끝", str((sb2.value(), sb2.maximum())))
tr.release_land(); sb2.setValue(sb2.maximum() // 2)
v2 = sb2.value(); grow(tr.view); spin(0.1)
chk(sb2.value() == v2, "L2 놓은 뒤에는 따라가지 않음", str((v2, sb2.value())))
if ScrollLander is not None:
    chk(isinstance(getattr(tr, "_lander", None), ScrollLander), "L4 번역창이 ScrollLander 를 씀")

# L3 발표 우측 패널
from viewer.widgets.pres_side_panel import PresSidePanel
host = QWidget(); host.resize(900, 700); host.show()
sp = PresSidePanel(host, kind="text", pin=True); sp.setGeometry(500, 0, 380, 300); sp.show(); spin()
sp.set_content(0, LINES, ["w%d" % k for k in range(40)]); spin()
sb3 = sp.text_view.verticalScrollBar()
sp._land("end"); spin(0.05)
grow(sp.text_view); spin(0.1)
chk(sb3.maximum() > 0 and sb3.value() == sb3.maximum(), "L3 패널 텍스트 칸 끝에 붙어 있음", str((sb3.value(), sb3.maximum())))
wheel(sp.text_view, 120); spin(0.1)
v3 = sb3.value(); grow(sp.text_view); spin(0.1)
chk(sb3.value() == v3 and v3 < sb3.maximum(), "L3 휠로 놓은 뒤에는 따라가지 않음", str((v3, sb3.value(), sb3.maximum())))
sp.set_kind("translate") if hasattr(sp, "set_kind") else setattr(sp, "_kind", "translate")
spin()
sp.tr_pane.view.setPlainText("\n".join(LINES)); spin()
sp._land("end"); spin(0.05)
chk(getattr(getattr(sp.tr_pane, "_lander", None), "active", lambda: False)(),
    "L3 번역 칸은 번역창의 자리 잡기(tr_pane.land)를 씀")
if ScrollLander is not None:
    ls = getattr(sp, "_landers", {}) or {}
    chk(all(isinstance(ls.get(k), ScrollLander) for k in ("text", "vocab")), "L4 발표 패널 텍스트·단어장 칸이 ScrollLander 를 씀", str(ls))

print()
print("실패 %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
