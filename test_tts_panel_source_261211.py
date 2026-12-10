# -*- coding: utf-8 -*-
"""261211-3(영상·음성 SOT §1.7 '★ 읽는 글 = 텍스트 창 줄'): 본문 읽기는 텍스트 창이 보여 주는 줄을 읽는다.

사용자 원문: "읽기시 텍스트창의 내용을 기준으로 읽게 해. (머리말, 꼬리말 읽지 않기 등)"
결정(사용자, 261211): 텍스트 창 그대로 — 창이 보여 주는 줄은 다 읽고(표 칸·그림 설명 포함), 창이 빼는 것(머리말·꼬리말·
'표·그림 생략' 의 표·그림)은 읽지 않는다. 창을 닫았을 때·전체화면에서도 같은 규칙.
종전: 읽기는 `display_rows`(늘 tables='lines', study.db 낱말 그대로)로 따로 뽑아 창과 인자가 달랐다 — '표·그림 생략'(기본 켬)이면
창에 없는 표 칸을 읽었다.
실제 창·실제 ▶ 단추(1회)로, 머리말·꼬리말·표가 든 3쪽 PDF(이 검사가 만든다).
  A 텍스트 창을 열지 않고 ▶ → 머리말·꼬리말·표 칸을 읽지 않고 본문은 읽는다
  B 텍스트 창을 연 채 ▶ → 읽는 문장은 모두 창의 줄에 있고, 읽는 동안 창 현재 줄 = 읽는 줄, 본문 읽기 강조 자리 = 창 줄의 자리
  C 창에서 '표·그림 생략' 을 끄면 → 표 칸도 읽는다(창이 보여 주므로)
  D 전체화면(발표) ▶ → '표·그림 생략' 켬이면 표 칸을 읽지 않는다
수정 전 코드: A·B·D 실패(창에 없는 표 칸을 읽고, 표 칸을 다음 본문과 한 문장으로 이어 창 줄과 어긋남)."""
import os, sys, tempfile, shutil, time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication, QToolButton
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tts_panelsrc_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.25


class TimedTts:
    def __init__(self):
        self.said = []
        self._until = 0.0

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append(text)
        self._until = time.time() + SAY_S
        return True

    def speak(self, text, lang="eng", queue=False):
        return self.speak_reading(text)

    def is_speaking(self):
        return time.time() < self._until

    def saw_speaking(self):
        return True

    def stop(self):
        self._until = 0.0

    def __getattr__(self, name):
        return lambda *a, **k: None


def wait_until(cond, budget=6.0):
    t0 = time.time()
    while time.time() - t0 < budget:
        QTest.qWait(30)
        if cond():
            return True
    return False


HEAD = "Road Manual Running Header"
BODY = [["Alpha bravo charlie delta echo.", "Foxtrot golf hotel india juliet."],
        ["Kilo lima mike november oscar.", "Papa quebec romeo sierra tango."],
        ["Uniform victor whiskey xray yankee.", "Zulu alpha bravo charlie delta."]]


def build(dst):
    d = fitz.open()
    for k in range(3):
        pg = d.new_page(width=595, height=842)
        pg.insert_text((72, 40), HEAD, fontsize=9)
        pg.insert_text((290, 815), "- %d -" % (k + 1), fontsize=9)
        pg.insert_text((72, 110), BODY[k][0], fontsize=12)
        if k == 0:
            pg.insert_text((80, 150), "Table 1. Test results", fontsize=9)
            x = [80.0, 230.0, 380.0, 515.0]
            y = [160.0, 182.0, 204.0, 226.0]
            for yy in y:
                pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
            for xx in x:
                pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
            for r in range(3):
                for c in range(3):
                    pg.insert_text((x[c] + 6, y[r] + 15), "Cell r%dc%d" % (r, c), fontsize=9)
        pg.insert_text((72, 300), BODY[k][1], fontsize=12)
    d.save(dst); d.close()


def bad(said):
    return [s for s in said if "Cell" in s or "Header" in s or "- 1 -" in s or "[표" in s]


root = tempfile.mkdtemp(prefix="polypdf_ttspanel_")
mw = None
try:
    src = os.path.join(root, "doc.pdf")
    build(src)
    import test_fixtures as _fx
    _fx.tts_sapi_only()
    _fx.autotag_off()
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    _fx.autotag_off(mw)
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    mw._load_main(HistoryItem(src, 0, "", "bookmark"), sync=True); QTest.qWait(400)
    _fx.wait_main_open()
    ra = mw.read_aloud
    tp = mw.text_panel
    for a in mw.btn_read.menu().actions():
        if a.isCheckable() and a.text() == "1회":
            a.trigger()
    chk(tp.cb_omit.isChecked(), "준비 — 텍스트 창 '표·그림 생략' 기본 켬")
    chk(mw._text_panel_shown() is None, "준비 — 텍스트 창은 열지 않았다")

    def read_page(budget=8.0):
        n = len(sapi.said)
        QTest.mouseClick(mw.btn_read, Qt.MouseButton.LeftButton); app.processEvents()
        wait_until(lambda: len(sapi.said) > n and not ra.is_active(), budget)
        ra.stop(); QTest.qWait(150)
        return sapi.said[n:]

    # ---- A 창을 열지 않고 ----
    said = read_page()
    chk(said and not bad(said), "A 창을 닫은 채 — 머리말·꼬리말·표 칸을 읽지 않는다", str(bad(said)[:3]))
    chk(any(s.startswith("Alpha") for s in said) and any(s.startswith("Foxtrot") for s in said),
        "A 본문은 읽는다", str(said))

    # ---- B 창을 연 채 ----
    mw._vm_text(); QTest.qWait(300)
    wait_until(lambda: tp.row_count() >= 2 and tp.page() == 0, 10)
    rows = [r.get("text") or "" for r in tp.rows()]
    chk(rows and not any("Cell" in t for t in rows), "B 준비 — 창에 표 칸이 없다('표·그림 생략')", str(rows))
    n0 = len(sapi.said)
    QTest.mouseClick(mw.btn_read, Qt.MouseButton.LeftButton); app.processEvents()
    seen = []
    t0 = time.time()
    while time.time() - t0 < 8 and (ra.is_active() or len(sapi.said) == n0):
        QTest.qWait(30)
        si = ra._si
        if ra.is_active() and 0 <= si < len(ra._sents) and 0 <= tp.current_line() < tp.row_count():
            row = tp.rows()[tp.current_line()]
            rcs = [tuple(x) for x in (row.get("rects") or [row.get("rect")])]
            mine = [tuple(x) for x in ra._srects[si]]       # 이은 문장이면 두 줄 자리 — 창 줄의 자리가 모두 들어 있어야
            seen.append((ra._sents[si][:6] in (row.get("text") or ""), bool(rcs) and all(x in mine for x in rcs)))
    said = sapi.said[n0:]
    ra.stop(); QTest.qWait(150)
    chk(said and all(any(s[:12] in t for t in rows) for s in said), "B 읽는 문장은 모두 창의 줄에 있다", str(said))
    chk(seen and sum(a for a, _b in seen) >= 0.8 * len(seen), "B 읽는 동안 창 현재 줄 = 읽는 줄",
        "%d/%d" % (sum(a for a, _b in seen), len(seen)))
    chk(seen and sum(b for _a, b in seen) >= 0.8 * len(seen), "B 본문 읽기 강조 자리 = 창 줄의 자리",
        "%d/%d" % (sum(b for _a, b in seen), len(seen)))

    # ---- C '표·그림 생략' 끄기 ----
    tp.cb_omit.setChecked(False); QTest.qWait(300)
    wait_until(lambda: any("Cell" in (r.get("text") or "") for r in tp.rows()), 10)
    chk(any("Cell" in (r.get("text") or "") for r in tp.rows()), "C 준비 — 끄면 창에 표 칸")
    said = read_page()
    chk(any("Cell" in s for s in said), "C 창이 표 칸을 보여 주면 읽기도 읽는다", str(said))
    tp.cb_omit.setChecked(True); QTest.qWait(300)

    # ---- D 전체화면 ----
    mw._open_presentation(); QTest.qWait(500)
    pw = mw._present
    pw.resize(1280, 720); QTest.qWait(200)
    btn = pw.findChild(QToolButton, "pres_read")
    n = len(sapi.said)
    pw._show_topbar(); QTest.qWait(100)
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))
    wait_until(lambda: len(sapi.said) > n and not ra.is_active(), 8)
    ra.stop(); QTest.qWait(150)
    said = sapi.said[n:]
    chk(said and not bad(said) and any(s.startswith("Alpha") for s in said),
        "D 전체화면 — 머리말·꼬리말·표 칸을 읽지 않는다", str(said))
finally:
    try:
        mw.read_aloud.stop()
    except Exception:
        pass
    try:
        guard.uninstall()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
