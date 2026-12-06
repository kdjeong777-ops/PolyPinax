# -*- coding: utf-8 -*-
"""261205-28: 발표 우측 패널 — 줄 끝을 넘는 ↑↓·휠은 앞·뒤 쪽 · 핀 기억으로 시작한 창의 본문 자리 (발표 SOT §6.5).

실제 키·휠 이벤트로 본다(검사 작성 SOT §14.7.2).
C1. 끝 줄에서 ↓ → 다음 쪽(발표도), 패널 현재 줄은 새 쪽 첫 줄
C2. 첫 줄에서 ↑ → 앞 쪽, 상하 2분할이면 아래 반쪽, 패널 현재 줄은 끝 줄
C3. 파일 첫 쪽 첫 줄에서 ↑ 은 머묾
C4. 패널 글 칸이 끝까지 스크롤된 뒤 휠 아래 → 다음 쪽
P1. 핀 기억 — 숨은 채 모니터 크기를 받고 보인 창: 본문 여백 = 패널 폭, 라벨 그림 자리 = 쪽 변환 자리(링크 밑줄이 맞는 자리)
수정 전 코드: 끝에서 머물고(261205-25), 숨은 채 렌더가 여백 0 을 남겨 C1·C2·C4·P1 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, QPointF, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pressidecross261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


class _Wheel(QWheelEvent):
    ts = 0

    def timestamp(self):
        return self.ts


def wheel(target, dy, at=QPoint(20, 20)):
    ev = _Wheel(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(0, 0), QPoint(0, dy),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    ev.ts = int(time.perf_counter() * 1000.0) & 0xFFFFFFFF
    QApplication.sendEvent(target, ev)


root = Path(tempfile.mkdtemp(prefix="pressidecross261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow

    pb = root / "port.pdf"
    d = fitz.open()
    for p in range(3):
        pg = d.new_page(width=595, height=842)
        for k in range(3):
            pg.insert_text((60, 80 + k * 60), "P%dTOP%d" % (p, k), fontsize=22)
            pg.insert_text((60, 620 + k * 60), "P%dBOT%d" % (p, k), fontsize=22)
        for k in range(12):
            pg.insert_text((60, 300 + k * 22), "P%dMID%d" % (p, k), fontsize=12)
    d.save(str(pb)); d.close()

    def rows_of(path, page0):
        dd = fitz.open(str(path)); pg = dd[int(page0)]
        rows = []
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                t = "".join(s["text"] for s in ln["spans"]).strip()
                if t:
                    rows.append({"text": t, "rect": tuple(ln["bbox"])})
        dd.close()
        rows.sort(key=lambda r: r["rect"][1])
        return rows

    def text_resolver(path, page0, done):
        rows = rows_of(path, page0)
        QTimer.singleShot(20, lambda: done(rows, True))

    def make(start=0):
        return PresentationWindow(str(pb), start, None, side_text_resolver=text_resolver,
                                  side_vocab_resolver=lambda p, g: None,
                                  side_panel=True, side_kind="text", side_pin=True)

    w = make(1)
    w.resize(1280, 720); w.show(); spin(0.3)
    w._render(); spin(0.4)
    sp = w._side

    def cur_text():
        key = (str(pb), sp.page())
        rows = [t for t, _r in (w._side_rows.get(key) or [])]
        i = sp.current()
        return rows[i] if 0 <= i < len(rows) else ""

    chk(sp.isVisible() and w._page == 1 and len(w._side_rows.get((str(pb), 1)) or []) == 18, "C 준비 — p.2·패널 줄 열여덟")
    # C1
    sp.set_current(17); spin(0.05)
    QTest.keyClick(w, Qt.Key.Key_Down); spin(0.4)
    chk(w._page == 2 and sp.page() == 2 and cur_text() == "P2TOP0" and w._split_half == 0,
        "C1 끝 줄에서 ↓ → 다음 쪽·패널 첫 줄", str((w._page, sp.page(), cur_text(), w._split_half)))
    # C2
    QTest.keyClick(w, Qt.Key.Key_Up); spin(0.4)
    chk(w._page == 1 and sp.page() == 1 and cur_text() == "P1BOT2" and w._split_half == 1,
        "C2 첫 줄에서 ↑ → 앞 쪽 아래 반쪽·패널 끝 줄", str((w._page, sp.page(), cur_text(), w._split_half)))
    # C3
    w._go(0); spin(0.4)
    sp.set_current(0); spin(0.05)
    QTest.keyClick(w, Qt.Key.Key_Up); spin(0.3)
    chk(w._page == 0 and cur_text() == "P0TOP0", "C3 파일 첫 쪽 첫 줄에서 ↑ 은 머묾", str((w._page, cur_text())))
    # C4 — 글 칸이 끝까지 스크롤된 뒤 휠 아래
    sp.set_font_pt(40); spin(0.3)
    v = sp.text_view
    sb = v.verticalScrollBar()
    sb.setValue(sb.maximum()); spin(0.1)
    chk(sb.maximum() > 0, "C4 준비 — 글 칸에 스크롤이 있음",
        str((sb.maximum(), v.viewport().height(), v.document().size().height(), sp.geometry(), sp.kind(), v.isVisible())))
    wheel(v.viewport(), -120); spin(0.4)
    chk(w._page == 1 and sp.page() == 1, "C4 끝까지 스크롤된 뒤 휠 아래 → 다음 쪽", str((w._page, sp.page())))
    sb = v.verticalScrollBar()
    if sb.value() < sb.maximum():
        wheel(v.viewport(), -120); spin(0.4)
        chk(w._page == 1, "C4 끝이 아니면 휠은 글만 스크롤(쪽 그대로)", str(w._page))
    w.close(); spin(0.2)

    # ===== P1. 핀 기억 시작 — 숨은 채 크기 =====
    w = make(0)
    w.setGeometry(0, 0, 1600, 900)      # show_presentation: 숨은 채 모니터 크기로
    w._render()
    w.show(); spin(0.5)
    w._render(); spin(0.4)              # show_presentation 끝 렌더
    sp = w._side
    rv = w._side_reserve()
    mr = w.layout().contentsMargins().right()
    chk(rv == sp.width() and mr == rv, "P1 본문 여백 = 패널 폭", str((rv, mr, sp.width())))
    lab = w._label.geometry()
    pmw = w._label.pixmap().width()
    shown_x = lab.x() + (lab.width() - pmw) // 2
    clip = w._page_xf[0][1]
    chk(abs(shown_x - clip.x()) <= 1, "P1 라벨 그림 자리 = 쪽 변환 자리(밑줄이 맞음)", str((shown_x, clip.x())))
    chk(clip.right() <= w.width() - sp.width() + 1, "P1 쪽이 패널 왼쪽에(가리지 않음)", str((clip, sp.width())))
    w.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
