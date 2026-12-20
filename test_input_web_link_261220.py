# -*- coding: utf-8 -*-
"""261211-206: 본문 PDF 의 웹·메일 주소 링크 — 확인 창을 거쳐 브라우저로 (입력 장치 SOT §4.2 '웹 주소').

A. 실제 마우스 누름 → 확인 창에 **여는 주소 그대로**, [취소] 면 안 엶, [열기] 면 그 주소 하나(브라우저는 가짜)
B. `file:`·`javascript:`·다른 파일·프로그램 링크·앱 표식(`polypdf-resign:`)은 창도 안 뜨고 포인터도 그대로
C. 거르기 — 제어·양방향·폭 없는 글자, 한글 도메인, `user@`, 첨부 mailto, 호스트 없음, 너무 긴 주소
D. 포인터 손가락·주소 풍선, 손바닥 도구면 누르기가 안 됨, 쪽 안 링크는 종전대로
수정 전 코드: 웹 주소를 눌러도 아무 일 없음.
"""
import os, sys, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPointF, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QDialog, QPlainTextEdit, QPushButton, QToolTip, QLabel
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_weblink_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "웹 링크", echo=False)
import test_fixtures as fx
fx.autotag_off()
fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append(f"{t.__name__}: {v}")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8, ms=15):
    for _ in range(n):
        app.processEvents(); QTest.qWait(ms)


L, NO, NM = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier


def mouse(mv, kind, pt, button, buttons):
    vp = mv.view.viewport()
    QApplication.sendEvent(vp, QMouseEvent(kind, QPointF(pt), QPointF(vp.mapToGlobal(pt.toPoint())), button, buttons, NM))
    app.processEvents()


def at(mv, r):
    z = mv._zoom or 1.0
    return QPointF(mv.view.mapFromScene(QPointF((r.x0 + r.x1) / 2 * z, (r.y0 + r.y1) / 2 * z)))


def click(mv, r):
    p = at(mv, r)
    mouse(mv, QEvent.Type.MouseMove, p, NO, NO)
    mouse(mv, QEvent.Type.MouseButtonPress, p, L, L)
    mouse(mv, QEvent.Type.MouseButtonRelease, p, L, NO)
    spin()


U = "https://example.com/a/b.html?q=1&r=%20x"
BOX = {k: fitz.Rect(72, 60 + 60 * i, 300, 100 + 60 * i) for i, k in enumerate(
    ("web", "mail", "goto", "file", "js", "resign", "gotor", "launch"))}
root = Path(tempfile.mkdtemp(prefix="polypdf_weblink_"))
try:
    src = root / "doc.pdf"
    d = fitz.open()
    for i in range(3):
        d.new_page(width=595, height=842).insert_text((72, 700), "page %d" % (i + 1))
    p = d[0]
    for k, uri in (("web", U), ("mail", "mailto:a@example.com?subject=hi"), ("file", "file:///C:/Windows/notepad.exe"),
                   ("js", "javascript:alert(1)"), ("resign", "polypdf-resign:Sig1")):
        p.insert_link({"kind": fitz.LINK_URI, "from": BOX[k], "uri": uri})
    p.insert_link({"kind": fitz.LINK_GOTO, "from": BOX["goto"], "page": 2, "to": fitz.Point(0, 0)})
    p.insert_link({"kind": fitz.LINK_GOTOR, "from": BOX["gotor"], "file": "other.pdf", "page": 0, "to": fitz.Point(0, 0)})
    p.insert_link({"kind": fitz.LINK_LAUNCH, "from": BOX["launch"], "file": "run.exe"})
    d.save(str(src)); d.close()

    from viewer.app import MainWindow
    mw = MainWindow()
    mw.resize(1300, 900); mw.show(); spin()
    mw.open_pdf(str(src)); fx.wait_main_open(mw); spin(20)
    mv = mw.main_view
    chk(mv.current_page() == 0 and mv._doc is not None, "준비: 문서를 열었다")

    shown, opened = [], []
    answer = [QDialog.DialogCode.Rejected]

    def fake_exec(self, *a):
        ed = self.findChild(QPlainTextEdit, "linkUrl")
        shown.append((ed.toPlainText() if ed else None, self.findChild(QLabel, "linkSite").text() if ed else None,
                      [b.text() for b in self.findChildren(QPushButton) if b.isDefault()]))
        return answer[0]
    QDialog.exec = fake_exec
    try:
        from viewer import pdf_links
    except ImportError:
        pdf_links = None
    if pdf_links is not None:
        pdf_links.open_external = lambda u: opened.append(u) or True

    # A
    click(mv, BOX["web"])
    chk(len(shown) == 1 and shown[0][0] == U and shown[0][1] == "example.com", "A 누르면 확인 창에 주소 전체·사이트", str(shown))
    chk(not opened, "A [취소] 면 열지 않는다", str(opened))
    answer[0] = QDialog.DialogCode.Accepted
    click(mv, BOX["web"])
    chk(opened == [U] and len(shown) == 2, "A [열기] 면 보인 주소 그대로 한 번", str(opened))
    click(mv, BOX["mail"])
    chk(opened[-1:] == ["mailto:a@example.com?subject=hi"], "A 메일 주소도", str(opened))
    chk(all(s[2] and s[2] != ["열기"] for s in shown) and bool(shown), "A Enter(기본 단추)는 취소", str(shown))
    chk(mv.current_page() == 0, "A 쪽은 그대로")
    # B
    n, m = len(shown), len(opened)
    for k in ("file", "js", "resign", "gotor", "launch"):
        click(mv, BOX[k])
        chk(len(shown) == n and len(opened) == m and mv.view.viewport().cursor().shape() != Qt.CursorShape.PointingHandCursor,
            "B %s 링크는 열지 않는다(창·손가락 없음)" % k)
    # D
    p0 = at(mv, BOX["web"])
    mouse(mv, QEvent.Type.MouseMove, p0, NO, NO)
    chk(mv.view.viewport().cursor().shape() == Qt.CursorShape.PointingHandCursor, "D 웹 주소 위 손가락")
    chk("example.com" in QToolTip.text(), "D 풍선에 주소", repr(QToolTip.text()))
    mouse(mv, QEvent.Type.MouseMove, QPointF(5, 5), NO, NO)
    chk(mv.view.viewport().cursor().shape() != Qt.CursorShape.PointingHandCursor, "D 벗어나면 그 전 모양")
    mv._on_draw_pan(); spin(3)
    n = len(shown)
    click(mv, BOX["web"])
    chk(len(shown) == n, "D 손바닥 도구면 누르기가 안 된다")
    mv._on_draw_pan(); spin(3)
    click(mv, BOX["goto"])
    chk(mv.current_page() == 2 and len(shown) == n, "D 쪽 안 링크는 종전대로 그 쪽으로", str(mv.current_page()))
    # C
    if pdf_links is None:
        chk(False, "C 거르기 모듈이 있다")
    else:
        w = pdf_links.web_target
        chk(w("ht\ttps://exam\u202eple.com/\u200ba\n") == "https://example.com/a", "C 제어·양방향·폭 없는 글자를 걷는다",
            repr(w("ht\ttps://exam\u202eple.com/\u200ba\n")))
        k = w("https://한글.com/가")
        chk(bool(k) and k.isascii() and "xn--" in k, "C 한글 도메인은 ASCII 로 보인다", repr(k))
        for bad in ("https://google.com@evil.com/", "https:///x", "http:", "mailto:", "mailto:a@b.com?attach=C:/x",
                    "data:text/html,x", "JAVASCRIPT:x", "//example.com", "www.example.com", "https://a.com/" + "x" * 5000, None, 3):
            chk(w(bad) is None, "C 거른다: %r" % (str(bad)[:40],), repr(w(bad)))
        from PyQt6.QtCore import QUrl
        for good in (U, "HTTP://Example.com:8080/A%2Fb#f", "https://example.com/가 나"):
            g = w(good)
            chk(bool(g) and bytes(QUrl(g, QUrl.ParsingMode.StrictMode).toEncoded()).decode() == g,
                "C 보이는 주소 = 여는 주소: %s" % good, repr(g))
        chk(pdf_links.ask_and_open(mw, "file:///C:/x.exe") is False, "C 직접 불러도 다시 거른다")
    chk(not errs, "처리 안 된 예외 없음", str(errs[:3]))
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % e)
shutil.rmtree(root, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else "FAILED: %d" % len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
