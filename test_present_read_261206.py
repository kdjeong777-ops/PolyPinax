# -*- coding: utf-8 -*-
"""261205-73: 발표 띠 '본문 읽기' — 발표 창에서 원문·번역문 읽기, 읽는 자리를 따라 이동 (발표 SOT §6.8).

사용자 지시 "전체화면에서 본문 또는 번역문 읽기 추가해. 읽는 위치에 따라 이동하게 해. (숨긴메뉴에 버튼 추가)".
결정: 본화면과 같은 단추 하나 · 지금처럼 파란 줄이 따라감 · 번역문은 발표 우측 패널 번역 · 넘긴 쪽부터 다시, 닫으면 멈춤.

실제 길로 — 창을 띄우고 F5 길(`_open_presentation`)로 발표 창을 연 뒤 띠의 읽기 단추를 마우스로 누른다.
R1. 띠 첫 줄 '우측 패널' 다음에 읽기 분할 단추가 있고, 누르면 발표 창이 읽기 대상(본화면 단추는 ▶ 그대로)
R2. 읽는 문장 자리 바로 아래 파란 밑줄 픽셀 — 우측 패널은 접힌 채
R3. 다음 쪽 문장을 읽으면 발표 쪽이 따라간다
R4. 상하 2분할 — 아래 반쪽 문장을 읽으면 아래 반쪽으로
R5. 읽는 중 쪽 넘김 키 → 그 쪽부터 다시 읽음 · 반쪽만 바꾸면 처음부터 다시 읽지 않음
R6. 번역문 — 우측 패널이 접혀 있어도 패널 번역 부품의 글을 읽고, 본화면 텍스트 창 번역은 켜지 않는다
R7. 닫으면 읽기 멈춤·대상 본화면
수정 전 코드: 띠에 읽기 단추가 없어 R1 부터 실패.
"""
import os, sys, tempfile, shutil, time, re

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication, QToolButton
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_present_read_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


SAY_S = 0.3


class TimedTts:
    """SAPI 모양 — 한 문장에 SAY_S 초. 무엇을 언제 읽었는지 적는다."""
    def __init__(self):
        self.said = []
        self._until = 0.0

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append((time.time(), text))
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


def is_blue(c):
    return c.blue() > 150 and c.blue() - c.red() > 80 and c.blue() - c.green() > 40


def blue_near(img, x0, x1, y0, y1):
    n = 0
    for y in range(max(0, int(y0)), min(img.height(), int(y1) + 1)):
        for x in range(max(0, int(x0)), min(img.width(), int(x1) + 1), 2):
            if is_blue(img.pixelColor(x, y)):
                n += 1
    return n


def wait_until(cond, budget=6.0):
    t0 = time.time()
    while time.time() - t0 < budget:
        QTest.qWait(40)
        if cond():
            return True
    return False


SENT = re.compile(r"Page (\d+) sentence (\d+)")


def ps(text):
    m = SENT.search(text or "")
    return (int(m.group(1)) - 1, int(m.group(2))) if m else (None, None)


class _Stop(Exception):
    pass


PAGES = 4
root = tempfile.mkdtemp(prefix="polypdf_presread_")
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    for i in range(PAGES):
        pg = d.new_page(width=595, height=842)
        for j, y in enumerate((110, 150, 190, 700, 740)):     # 위 반쪽 셋 · 아래 반쪽 둘
            pg.insert_text((72, y), "Page %d sentence %d is here." % (i + 1, j + 1), fontsize=14)
    d.save(src); d.close()

    from viewer.app import MainWindow
    import test_fixtures as _fx
    _fx.tts_sapi_only()
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 900); mw.show(); app.processEvents()
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    mw._load_main(HistoryItem(src, 0, "", "bookmark")); QTest.qWait(800)
    _fx.wait_main_open()
    ra = mw.read_aloud
    for a in mw.btn_read.menu().actions():
        if a.isCheckable() and a.text() == "전체":
            a.trigger()
    app.processEvents()
    tr_was = mw.text_panel.translate_enabled()

    def open_pres():
        mw._open_presentation(); QTest.qWait(500)
        w = mw._present
        w.resize(1280, 720); QTest.qWait(200)
        return w

    def press(w, btn):
        w._show_topbar(); QTest.qWait(100)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))
        QTest.qWait(80)

    w = open_pres()
    btn = w.findChild(QToolButton, "pres_read")
    chk(btn is not None, "R1 띠에 읽기 단추(pres_read)")
    if btn is None:
        raise _Stop()                         # 수정 전 코드 — 더 볼 것이 없다
    row = w._tb_row1
    chk(row.indexOf(btn) == row.indexOf(w._tb_side) + 1, "R1 단추 자리 = '우측 패널' 다음",
        str((row.indexOf(btn), row.indexOf(w._tb_side))))
    chk(btn.menu() is not None and any(a.text() == "번역문" for a in btn.menu().actions()),
        "R1 ▾ 메뉴 — 본화면과 같은 원문/번역문·구간")

    # ---- R1~R3: 2분할 끔, 1쪽부터 ----
    w.set_split(False); w._go(0); QTest.qWait(200)
    sapi.said.clear()
    press(w, btn)
    tgt = getattr(w, "_read_target", None)
    chk(ra.is_active() and tgt is not None and ra._view is tgt, "R1 누르면 발표 창이 읽기 대상")
    chk(btn.property("playing") is True and mw.btn_read.property("playing") is False,
        "R1 띠 단추 ■ · 본화면 단추 ▶", str((btn.property("playing"), mw.btn_read.property("playing"))))
    chk(not w._side.isVisible(), "R2 준비 — 우측 패널은 접힌 채")
    ok = wait_until(lambda: sapi.said and w._read_mark is not None, 3.0)
    chk(ok, "R2 읽는 자리가 생김")
    if ok:
        w._hide_topbar(); QTest.qWait(120)
        pg, qs = w._read_mark
        t, clip = w._page_xf[pg]
        sr = t.mapRect(qs[0])
        img = w.grab().toImage()
        under = blue_near(img, sr.left() + 3, sr.right() - 3, sr.bottom() - 1, sr.bottom() + 7)
        chk(under > 10, "R2 읽는 문장 바로 아래 파란 밑줄 픽셀", str(under))
        far = blue_near(img, sr.left() + 3, sr.right() - 3, sr.bottom() + 60, sr.bottom() + 120)
        chk(far == 0, "R2 다른 곳에는 파란 밑줄 없음", str(far))
    ok = wait_until(lambda: any(ps(s)[0] == 1 for _t, s in sapi.said), 6.0)
    QTest.qWait(150)
    chk(ok and w._page == 1, "R3 다음 쪽을 읽으면 발표 쪽이 따라간다", "page=%s" % w._page)

    # ---- R5: 쪽 넘김 키 → 그 쪽부터 ----
    w.setFocus(); QTest.qWait(50)
    t_flip = time.time()
    QTest.keyClick(w, Qt.Key.Key_PageDown); QTest.qWait(50)
    flipped_to = w._page
    ok = wait_until(lambda: any(ps(s) == (flipped_to, 1) for t, s in sapi.said if t >= t_flip), 2.0)
    chk(flipped_to == 2 and ok, "R5 넘긴 쪽 첫 문장부터 다시 읽음", "page=%s said=%s" % (
        flipped_to, [s for t, s in sapi.said if t >= t_flip][:3]))
    ra.stop(); QTest.qWait(150)
    chk(w._read_mark is None and btn.property("playing") is False, "R5 멈추면 파란 읽는 줄·■ 지움")

    # ---- R4: 상하 2분할 — 아래 반쪽 문장 ----
    w.set_split(True); w._go(0); QTest.qWait(250)
    chk(w._page_is_split() and w._split_half == 0, "R4 준비 — 2분할 위 반쪽")
    sapi.said.clear()
    press(w, btn)
    ok = wait_until(lambda: any(ps(s) == (0, 4) for _t, s in sapi.said), 4.0)
    QTest.qWait(150)
    chk(ok and w._page == 0 and w._split_half == 1, "R4 아래 반쪽 문장을 읽으면 아래 반쪽으로",
        "page=%s half=%s" % (w._page, w._split_half))
    # 반쪽만 바꾸기 — 처음부터 다시 읽지 않음
    ra.stop(); QTest.qWait(100)
    w._go(0); QTest.qWait(150)
    sapi.said.clear()
    press(w, btn)
    wait_until(lambda: len(sapi.said) >= 1, 2.0)
    t_half = time.time()
    w.setFocus(); QTest.keyClick(w, Qt.Key.Key_Down); QTest.qWait(700)
    after = [ps(s) for t, s in sapi.said if t >= t_half]
    chk(ra.is_active() and (0, 1) not in after and all(p == 0 for p, _k in after if p is not None),
        "R5 반쪽만 바꾸면 처음부터 다시 읽지 않음", str(after))
    ra.stop(); QTest.qWait(150)

    # ---- R6: 번역문 — 패널 접힌 채 패널 번역 ----
    from viewer.study import offline_mt

    class FakeMt:
        remember = True
        memory = None

        def loaded(self):
            return {"en-ko", "ko-en"}

        def unload(self):
            pass

        def translate_text(self, text, pair, terms=None):
            time.sleep(0.05)
            return text.replace("Page ", "[번역] Page ")

    offline_mt.Engine = FakeMt
    offline_mt.engine_importable = lambda: True
    offline_mt.model_ready = lambda pair=None: True
    for a in btn.menu().actions():
        if a.isCheckable() and a.text() == "번역문":
            a.trigger()
    app.processEvents()
    chk(ra.source == "번역문", "R6 띠 ▾ 메뉴에서 번역문 고름")
    w.set_split(False); w._go(1); QTest.qWait(200)
    sapi.said.clear()
    press(w, btn)
    ok = wait_until(lambda: any("[번역]" in s and ps(s)[0] == 1 for _t, s in sapi.said), 8.0)
    chk(ok, "R6 패널이 접힌 채 번역문을 읽음", str([s for _t, s in sapi.said][:3]))
    chk(not w._side.isVisible(), "R6 우측 패널은 접힌 그대로")
    chk(mw.text_panel.translate_enabled() == tr_was, "R6 본화면 텍스트 창 번역은 건드리지 않음")
    ra.stop(); QTest.qWait(150)
    chk(not w._side.tr_pane._keep_working, "R6 멈추면 패널 번역은 종전 규칙(숨으면 멈춤)")
    for a in btn.menu().actions():
        if a.isCheckable() and a.text() == "원문":
            a.trigger()

    # ---- R7: 닫으면 멈춤 ----
    press(w, btn)
    wait_until(lambda: ra.is_active() and sapi.said, 2.0)
    w._timer_force_close = True
    w.close(); QTest.qWait(300)
    chk(not ra.is_active(), "R7 닫으면 읽기 멈춤")
    chk(ra._view is None and ra._v is mw.main_view, "R7 읽기 대상 본화면으로")
    ra.stateChanged.emit(False)               # 지운 단추에 신호가 남지 않음(예외 없음)
    app.processEvents()
    mw.btn_read.click(); QTest.qWait(300)
    chk(ra.is_active() and ra._view is mw.main_view, "R7 닫은 뒤 본화면 ▶ 는 본화면을 읽음")
    ra.stop()
except _Stop:
    pass
finally:
    try:
        guard.uninstall()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7 — Qt 소멸 단계 충돌을 피한다
