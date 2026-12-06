# -*- coding: utf-8 -*-
"""261205-25: 발표 우측 패널이 펼쳐져 있으면 ↑↓ 는 패널 현재 줄 이동 — 발표 쪽은 넘기지 않음 (발표 SOT §3·§6.5 '키 ↑↓').

실제 키 이벤트(QTest.keyClick)로 본다(검사 작성 SOT §14.7.2).
K1. 핀 고정 패널(텍스트) — ↓ 첫 줄 → 다음 줄, ↑ 앞 줄, 발표 쪽·반쪽 그대로
K2. 끝 줄까지는 쪽 그대로 · 링크 밑줄 자리(_side_mark_rects)가 옮긴 줄 · 끝 줄에서 한 번 더 ↓ 은 다음 쪽(261205-28 — 종전 '머묾' 을 바꿈)
K3. 상하 2분할 — 위 반쪽에서 ↓ 로 아래 반쪽 줄로 가면 반쪽만 바뀜(쪽 그대로)
K4. PageDown 은 그대로 넘김 · 패널이 접히면 ↓ 이 종전대로 넘김
수정 전 코드: ↓ 가 쪽(반쪽)을 넘겨 K1~K3 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pressidekeys261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


root = Path(tempfile.mkdtemp(prefix="pressidekeys261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    from viewer.widgets import pres_side_panel as SP

    # 세로 쪽 2장 — 위에 TOP 셋, 아래에 BOT 셋(상하 2분할 기본 켜짐)
    pb = root / "port.pdf"
    d = fitz.open()
    for p in range(2):
        pg = d.new_page(width=595, height=842)
        for k in range(3):
            pg.insert_text((60, 80 + k * 60), "P%dTOP%d" % (p, k), fontsize=22)
            pg.insert_text((60, 620 + k * 60), "P%dBOT%d" % (p, k), fontsize=22)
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

    w = PresentationWindow(str(pb), 0, None, side_text_resolver=text_resolver,
                           side_vocab_resolver=lambda p, g: None,
                           side_panel=True, side_kind="text", side_pin=True)
    w.resize(1280, 720); w.show(); spin(0.3)
    w._render(); spin(0.4)
    sp = w._side
    chk(sp.isVisible() and sp.pinned() and w._page_is_split() and w._split_half == 0,
        "K 준비 — 핀 고정 패널·상하 2분할 위 반쪽")
    rows = [t for t, _r in (w._side_rows.get((str(pb), 0)) or [])]
    chk(len(rows) == 6, "K 준비 — 쪽 줄 여섯", str(rows))

    def cur_text():
        i = sp.current()
        return rows[i] if 0 <= i < len(rows) else ""

    # K1
    sp.set_current(0); spin(0.05)
    QTest.keyClick(w, Qt.Key.Key_Down); spin(0.2)
    chk(cur_text() == "P0TOP1" and w._page == 0 and w._split_half == 0,
        "K1 ↓ — 패널 다음 줄, 발표 쪽·반쪽 그대로", str((cur_text(), w._page, w._split_half)))
    QTest.keyClick(w, Qt.Key.Key_Up); spin(0.2)
    chk(cur_text() == "P0TOP0" and w._page == 0 and w._split_half == 0,
        "K1 ↑ — 패널 앞 줄, 발표 그대로", str((cur_text(), w._page, w._split_half)))
    QTest.keyClick(w, Qt.Key.Key_Up); spin(0.2)
    chk(cur_text() == "P0TOP0" and w._page == 0 and w._split_half == 0,
        "K1 첫 줄에서 ↑ — 머묾(앞으로 넘기지 않음)", str((cur_text(), w._page, w._split_half)))

    # K3 — 위 반쪽에서 ↓ 로 아래 반쪽 줄까지
    for _ in range(3):
        QTest.keyClick(w, Qt.Key.Key_Down); spin(0.15)
    chk(cur_text() == "P0BOT0" and w._page == 0 and w._split_half == 1,
        "K3 아래 반쪽 줄로 가면 반쪽만 바뀜(쪽 그대로)", str((cur_text(), w._page, w._split_half)))

    # K2 — 끝 줄까지 · 밑줄 자리 · 끝에서 한 번 더 ↓ 는 다음 쪽(261205-28)
    for _ in range(2):
        QTest.keyClick(w, Qt.Key.Key_Down); spin(0.15)
    chk(cur_text() == "P0BOT2" and w._page == 0 and w._split_half == 1,
        "K2 끝 줄까지 ↓ — 쪽 그대로", str((cur_text(), w._page, w._split_half)))
    mk = w._side_mark_rects() if hasattr(w, "_side_mark_rects") else []
    xf0 = w._page_xf.get(0)
    r_last = xf0[0].mapRect(w._side_rows[(str(pb), 0)][5][1]) if xf0 is not None else None
    chk(r_last is not None and len(mk) == 1 and abs(mk[0][0].top() - r_last.top()) < 1.5,
        "K2 링크 밑줄이 옮긴 줄에", str(mk))
    QTest.keyClick(w, Qt.Key.Key_Down); spin(0.4)
    chk(w._page == 1 and sp.page() == 1 and sp.current() == 0, "K2 끝 줄에서 한 번 더 ↓ — 다음 쪽·첫 줄(261205-28)",
        str((w._page, sp.page(), sp.current())))

    # K4 — PageDown 은 넘김, 패널이 접히면 ↓ 는 종전대로
    QTest.keyClick(w, Qt.Key.Key_PageDown); spin(0.3)
    chk(w._page == 1, "K4 PageDown 은 그대로 다음 쪽", str(w._page))
    QTest.mouseClick(sp._b_pin, Qt.MouseButton.LeftButton); spin(0.2)
    QTest.mouseMove(w, QPoint(200, 400)); spin(SP.SIDE_HIDE_MS / 1000.0 + 0.5)
    chk(not sp.isVisible(), "K4 준비 — 핀 풀고 접힘")
    QTest.keyClick(w, Qt.Key.Key_Home); spin(0.3)      # 첫 쪽 위 반쪽에서(마지막 쪽 끝이면 ↓ 는 파일 넘김 무장뿐)
    h0 = (w._page, w._split_half)
    QTest.keyClick(w, Qt.Key.Key_Down); spin(0.3)
    chk((w._page, w._split_half) != h0, "K4 패널이 접히면 ↓ 는 종전대로 넘김", str((h0, w._page, w._split_half)))
    w.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
