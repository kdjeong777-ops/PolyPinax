# -*- coding: utf-8 -*-
"""261211-1(영상·음성 SOT §1.3 '고른 곳부터', 발표 SOT §6.8 '고른 줄부터'): 누른 줄·번역창에서 고른 글·발표 우측 패널에서 누른 줄부터 읽는다.

사용자 원문(261210-9 재요청): "읽기시 현재 선택된 문장이나 단어가 있으면 선택한 문장이나 단어의 처음 부터 읽도록 수정해.(현재는 페이지의
첫부분부터 읽고 있어) · 텍스트창이 열려있을 경우 읽기시에 본화면, 텍스트창, 번역창에 읽는 위치를 동일하게 하이라이트하며 보여주도록해.
전체화면에서도 마찬가지로 적용해 (기존의 하이라이트 방식을 참고해)"
재현(실제 마우스): -9 는 끌어 고른 글자만 봤다. 텍스트 창이 열려 있으면 본문·텍스트 창·번역창에서 줄을 누르기만 해도 세 창에 같은 줄이
칠해지는데, ▶ 는 그것을 보지 않아 쪽 첫 문장부터 읽었다. 발표 창은 고른 것을 아예 보지 않았다.
실제 창·실제 마우스 누름·실제 ▶ 단추로 본다(텍스트 창은 `_vm_text`, 발표 창은 F5 길 `_open_presentation`).
  L1 텍스트 창이 열린 채 본문에서 넷째 줄을 누르고 ▶ → 넷째 줄부터
  L2 텍스트 창에서 셋째 줄을 누르고 ▶ → 셋째 줄부터
  L3 번역창에서 둘째 줄을 누르고 ▶ → 둘째 줄부터, 읽는 동안 텍스트 창·번역창 현재 줄이 읽는 줄을 따라감
  L4 다 읽은 뒤(읽기가 옮겨 둔 줄) 아무것도 누르지 않고 ▶ → 쪽 처음부터(읽기가 남긴 줄은 고른 것이 아니다)
  L5 번역창에서 넷째 줄을 끌어 고르고 ▶ → 넷째 줄부터
  L6 번역문으로 읽기 · 셋째 줄을 누르고 ▶ → 셋째 줄 번역부터
  P1 발표 우측 패널(텍스트)에서 넷째 줄을 누르고 ▶ → 넷째 줄부터, 패널 현재 줄 = 읽는 줄
  P2 발표 우측 패널(번역)에서 둘째 줄을 누르고 ▶ → 둘째 줄부터
  P3 그다음 ▶ (누르지 않음) → 쪽 처음부터
수정 전 코드: L1·L2·L3·L5·L6·P1·P2 가 쪽 첫 문장부터."""
import os, sys, tempfile, shutil, time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication, QToolButton
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tts_select2_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.35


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


# 번역기 가짜 — 개발 폴더에 실제 모델이 있어도(검사 작성 SOT §14.7.2 #30)
from viewer.study import offline_mt


class FakeMt:
    remember = True
    memory = None

    def loaded(self):
        return {"en-ko", "ko-en"}

    def unload(self):
        pass

    def translate_text(self, text, pair, terms=None):
        time.sleep(0.02)
        return "[번역] " + text


offline_mt.Engine = FakeMt
offline_mt.engine_importable = lambda: True
offline_mt.model_ready = lambda pair=None: True


def wait_until(cond, budget=6.0):
    t0 = time.time()
    while time.time() - t0 < budget:
        QTest.qWait(30)
        if cond():
            return True
    return False


def click_block(view, i):
    """QTextEdit 의 i 번째 줄(블록)을 마우스로 누른다(끌지 않은 클릭)."""
    blk = view.document().findBlockByNumber(i)
    c = QTextCursor(blk)
    c.setPosition(blk.position() + 2)
    r = view.cursorRect(c)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(r.center().x(), r.center().y()))
    QTest.qWait(150)


def drag_block(view, i):
    """QTextEdit 의 i 번째 줄을 처음부터 끝까지 마우스로 끌어 고른다."""
    blk = view.document().findBlockByNumber(i)
    c = QTextCursor(blk)
    c.setPosition(blk.position())
    p0 = view.cursorRect(c).center()
    c.setPosition(blk.position() + max(0, blk.length() - 1))
    p1 = view.cursorRect(c).center()
    vp = view.viewport()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
    for k in range(1, 7):
        QTest.mouseMove(vp, QPoint(p0.x() + (p1.x() - p0.x()) * k // 6, p0.y()))
        app.processEvents()
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    QTest.qWait(150)


LINES = ["Alpha bravo charlie delta.", "Echo foxtrot golf hotel.", "Golf hotel india juliet kilo.",
         "Lima mike november oscar papa.", "Quebec romeo sierra tango."]
root = tempfile.mkdtemp(prefix="polypdf_ttssel2_")
mw = None
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    for j, s in enumerate(LINES):
        pg.insert_text((72, 110 + 40 * j), s, fontsize=12)
    d.save(src); d.close()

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
    mv = mw.main_view
    ra = mw.read_aloud
    for a in mw.btn_read.menu().actions():
        if a.isCheckable() and a.text() == "1회":
            a.trigger()

    def pick_source(name):
        for a in mw.btn_read.menu().actions():
            if a.isCheckable() and a.text() == name:
                a.trigger()
        app.processEvents()

    def read_first(stop=True, budget=4.0):
        n = len(sapi.said)
        QTest.mouseClick(mw.btn_read, Qt.MouseButton.LeftButton); app.processEvents()
        wait_until(lambda: len(sapi.said) > n, budget)
        got = sapi.said[n] if len(sapi.said) > n else None
        if stop:
            ra.stop(); QTest.qWait(150)
        return got

    # ---- 텍스트 창 열기 ----
    tp = mw.text_panel
    mw._vm_text(); QTest.qWait(300)
    wait_until(lambda: tp.row_count() >= 5, 10)
    chk(tp.row_count() >= 5, "준비 — 텍스트 창에 줄", str(tp.row_count()))

    # ---- L1 본문에서 줄을 누름 ----
    mv._load_page_words()
    w = next(x for x in mv._page_words if x[4] == "mike")
    z = mv._zoom or 1.0
    p = mv.view.mapFromScene(QPointF((w[0] + w[2]) / 2 * z, (w[1] + w[3]) / 2 * z))
    QTest.mouseClick(mv.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p); QTest.qWait(200)
    chk(tp.current_line() == 3, "L1 준비 — 본문을 누르면 텍스트 창 현재 줄 = 넷째 줄", str(tp.current_line()))
    got = read_first()
    chk(bool(got) and got.startswith("Lima"), "L1 본문에서 누른 줄부터 읽는다", repr(got))

    # ---- L2 텍스트 창에서 줄을 누름 ----
    click_block(tp.edit, 2)
    chk(tp.current_line() == 2 and not tp.edit.textCursor().hasSelection(), "L2 준비 — 텍스트 창 셋째 줄을 누름")
    got = read_first()
    chk(bool(got) and got.startswith("Golf hotel india"), "L2 텍스트 창에서 누른 줄부터 읽는다", repr(got))

    # ---- L3 번역창에서 줄을 누름 · 읽는 동안 세 창이 따라감 ----
    tp.set_translate_enabled(True); QTest.qWait(200)
    pane = tp.tr_pane
    wait_until(lambda: pane.view.document().blockCount() == tp.row_count()
               and all(pane.text_of(i).startswith("[번역]") for i in range(tp.row_count())), 8)
    click_block(pane.view, 1)
    chk(tp.current_line() == 1, "L3 준비 — 번역창 둘째 줄을 누르면 텍스트 창 현재 줄 = 둘째 줄", str(tp.current_line()))
    n0 = len(sapi.said)
    got = read_first(stop=False)
    chk(bool(got) and got.startswith("Echo"), "L3 번역창에서 누른 줄부터 읽는다", repr(got))
    seen = []
    t0 = time.time()
    while time.time() - t0 < 6 and ra.is_active():
        QTest.qWait(40)
        si = ra._si
        if 0 <= si < len(ra._sents):
            seen.append((ra._sents[si][:5], (tp.rows()[tp.current_line()].get("text") or "")[:5],
                         getattr(pane, "_cur", None), tp.current_line()))
    ok = [x for x in seen if x[0] == x[1] and x[2] == x[3]]
    chk(seen and len(ok) >= 0.8 * len(seen) and len({x[0] for x in ok}) >= 3,
        "L3 읽는 동안 텍스트 창·번역창 현재 줄이 읽는 줄을 따라간다", "%d / %d %s" % (len(ok), len(seen), seen[-1:]))
    chk(not ra.is_active() and [s[:4] for s in sapi.said[n0:]] == ["Echo", "Golf", "Lima", "Queb"],
        "L3 고른 줄부터 쪽 끝까지 읽고 멈춘다(1회)", str(sapi.said[n0:]))

    # ---- L4 읽기가 남긴 줄은 고른 것이 아니다 ----
    chk(tp.current_line() == 4, "L4 준비 — 읽기가 텍스트 창 현재 줄을 끝 줄로 옮겨 둠", str(tp.current_line()))
    got = read_first()
    chk(bool(got) and got.startswith("Alpha"), "L4 누르지 않고 ▶ 면 쪽 처음부터", repr(got))

    # ---- L5 번역창에서 끌어 고름 ----
    drag_block(pane.view, 3)
    sel = pane.view.textCursor()
    chk(sel.hasSelection() and pane.view.document().findBlock(sel.selectionStart()).blockNumber() == 3,
        "L5 준비 — 번역창 넷째 줄을 끌어 고름", repr(sel.selectedText()))
    got = read_first()
    chk(bool(got) and got.startswith("Lima"), "L5 번역창에서 끌어 고른 줄부터 읽는다", repr(got))
    c = pane.view.textCursor(); c.clearSelection(); pane.view.setTextCursor(c)

    # ---- L6 번역문으로 읽기 ----
    pick_source("번역문")
    click_block(tp.edit, 2)
    got = read_first(budget=8.0)
    chk(bool(got) and got.startswith("[번역] Golf hotel india"), "L6 번역문도 누른 줄의 번역부터 읽는다", repr(got))
    pick_source("원문")

    # ---- P 발표 창 ----
    mw._open_presentation(); QTest.qWait(500)
    pw = mw._present
    pw.resize(1280, 720); QTest.qWait(200)
    btn = pw.findChild(QToolButton, "pres_read")
    chk(btn is not None, "P 준비 — 띠 읽기 단추")
    pw._show_topbar(); QTest.qWait(80)
    if not pw._side_on:
        QTest.mouseClick(pw._tb_side, Qt.MouseButton.LeftButton); QTest.qWait(200)
    pw._side.set_pinned(True); QTest.qWait(400)
    pw._hide_topbar(); QTest.qWait(100)
    sp = pw._side
    sp.set_kind("text"); QTest.qWait(200)
    wait_until(lambda: len(sp._texts) >= 5, 6)
    chk(sp.isVisible() and len(sp._texts) >= 5, "P 준비 — 우측 패널(텍스트) 펼침·줄", str(len(sp._texts)))

    def pres_read_first(stop=True, budget=4.0):
        n = len(sapi.said)
        pw._show_topbar(); QTest.qWait(100)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))
        wait_until(lambda: len(sapi.said) > n, budget)
        got_ = sapi.said[n] if len(sapi.said) > n else None
        if stop:
            ra.stop(); QTest.qWait(150)
        return got_

    click_block(sp.text_view, 3)
    chk(sp.current() == 3, "P1 준비 — 패널 넷째 줄을 누름", str(sp.current()))
    got = pres_read_first(stop=False)
    chk(bool(got) and got.startswith("Lima"), "P1 발표 우측 패널에서 누른 줄부터 읽는다", repr(got))
    QTest.qWait(150)
    chk(sp.current() == 3 and pw._read_mark is not None, "P1 패널 현재 줄 = 읽는 줄·발표 화면에 읽는 자리",
        (sp.current(), pw._read_mark is not None))
    wait_until(lambda: ra.is_active() and ra._si < len(ra._sents) and ra._sents[ra._si].startswith("Quebec"), 4)
    QTest.qWait(150)
    chk(sp.current() == 4, "P1 다음 문장으로 가면 패널 현재 줄도 따라간다", str(sp.current()))
    ra.stop(); QTest.qWait(150)

    sp.set_kind("translate"); QTest.qWait(300)
    wait_until(lambda: sp.tr_pane.view.document().blockCount() >= 5, 6)
    click_block(sp.tr_pane.view, 1)
    got = pres_read_first()
    chk(bool(got) and got.startswith("Echo"), "P2 발표 우측 패널(번역)에서 누른 줄부터 읽는다", repr(got))

    got = pres_read_first()
    chk(bool(got) and got.startswith("Alpha"), "P3 다시 누르지 않고 ▶ 면 쪽 처음부터", repr(got))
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
