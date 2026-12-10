# -*- coding: utf-8 -*-
"""261210-9(영상·음성 SOT §1.3 '고른 곳부터'·'읽는 자리 연계'): 고른 낱말의 처음부터 읽고, 읽는 자리를 텍스트 창 현재 줄로 잇는다.

사용자 원문: "읽기시 현재 페이지의 첫부분부터 읽고 있는데, 현재 선택한 문장나 단어가 있으면 그 문장이나 단어의 처음 부터 읽도록
수정해. 그리고, 현재 텍스트창과 번역창을 열었을 때, 보는 위치를 본 화면, 텍스트창 등이 연계되어 하이라이트해서 표시해주는 것을
읽기시에도 동일하게 적용하게 수정해"
실제 창·실제 읽기 단추·실제 텍스트 창(`_vm_text`)으로 본다. 본문 블록 선택은 끌기 처리기(`_sel_begin`·`_sel_update`)로 만든다.
  A 본문에서 셋째 문장의 'india' 를 고르고 ▶ → 첫 소리가 'india …' 로 시작(문장 앞 'Golf hotel' 은 읽지 않는다)
  B 텍스트 창에서 넷째 줄 'oscar' 를 글자로 고르고 ▶ → 첫 소리가 'oscar …'
  C 읽는 동안 텍스트 창 현재 줄이 읽는 문장의 줄을 따라가고, 본문 칠은 읽기 강조(텍스트 창 칠이 덮지 않는다)
  D 고른 글자가 없고 텍스트 창 현재 줄이 첫 줄이면 쪽 첫 문장부터(261211-1 부터 누른 줄은 그 줄부터 — test_tts_select_start_261211)
수정 전 코드로 A·B·C 실패."""
import os, sys, tempfile, shutil, time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tts_select_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.5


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


LINES = ["Alpha bravo charlie delta.", "Echo foxtrot golf hotel.", "Golf hotel india juliet kilo.",
         "Lima mike november oscar papa.", "Quebec romeo sierra tango."]
root = tempfile.mkdtemp(prefix="polypdf_ttssel_")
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

    def first_said_after(n, wait=2.0):
        t0 = time.time()
        while time.time() - t0 < wait and len(sapi.said) <= n:
            QTest.qWait(30)
        return sapi.said[n] if len(sapi.said) > n else None

    # ---- A 본문 블록 선택 ----
    mv._load_page_words()
    w = next((x for x in mv._page_words if x[4] == "india"), None)
    chk(w is not None, "준비 — 본문 낱말 'india'")
    cx, cy = (w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0
    mv._sel_begin(cx, cy); mv._sel_update(cx, cy)
    chk(mv._sel_text == "india", "준비 — 본문에서 'india' 를 골랐다", repr(mv._sel_text))
    n = len(sapi.said)
    mw.btn_read.click(); app.processEvents()
    got = first_said_after(n)
    chk(bool(got) and got.lower().startswith("india"), "A 본문에서 고른 낱말의 처음부터 읽는다", repr(got))
    ra.stop(); QTest.qWait(150)
    mv.clear_text_selection()

    # ---- 텍스트 창 열기 ----
    tp = mw.text_panel
    mw._vm_text(); QTest.qWait(300)
    t0 = time.time()
    while time.time() - t0 < 10 and not tp._rows:
        QTest.qWait(30)
    chk(tp.row_count() >= 5, "준비 — 텍스트 창에 줄", str(tp.row_count()))

    # ---- B 텍스트 창 글자 선택 ----
    li = next((i for i, r in enumerate(tp.rows()) if "oscar" in (r.get("text") or "")), -1)
    blk = tp.edit.document().findBlockByNumber(li)
    k = blk.text().find("oscar")
    c = QTextCursor(blk)
    c.setPosition(blk.position() + k)
    c.setPosition(blk.position() + k + 5, QTextCursor.MoveMode.KeepAnchor)
    tp.edit.setTextCursor(c); app.processEvents()
    chk(tp.edit.textCursor().selectedText() == "oscar", "준비 — 텍스트 창에서 'oscar' 를 골랐다")
    n = len(sapi.said)
    mw.btn_read.click(); app.processEvents()
    got = first_said_after(n)
    chk(bool(got) and got.lower().startswith("oscar"), "B 텍스트 창에서 고른 낱말의 처음부터 읽는다", repr(got))
    ra.stop(); QTest.qWait(150)

    # ---- C·D 읽는 자리 연계(고른 것 없음 → 첫 문장부터) ----
    c = tp.edit.textCursor(); c.clearSelection(); c.setPosition(0); tp.edit.setTextCursor(c)
    # 261211-1(SOT §1.3 '고른 곳부터' ④): 사용자가 고른 현재 줄은 그 줄부터 읽는다 — 종전처럼 끝 줄에 두면 끝 줄부터라
    #   현재 줄을 첫 줄에 둔다(읽기가 남긴 줄은 고른 것이 아니라는 것은 test_tts_select_start_261211 L4)
    tp.select_line(0); app.processEvents()
    n = len(sapi.said)
    mw.btn_read.click(); app.processEvents()
    got = first_said_after(n)
    chk(bool(got) and got.startswith("Alpha"), "D 고른 글자가 없고 현재 줄이 첫 줄이면 쪽 첫 문장부터", repr(got))
    seen = []
    t0 = time.time()
    while time.time() - t0 < 4 and ra.is_active():
        QTest.qWait(40)
        si = ra._si
        if 0 <= si < len(ra._sents):
            line = tp.current_line()
            seen.append((si, line, (tp.rows()[line].get("text") or "") if 0 <= line < tp.row_count() else "",
                         ra._sents[si], getattr(mv, "_word_hl_src", None)))
    ok_follow = [x for x in seen if x[3][:5] in x[2]]
    chk(len(seen) > 0 and len(ok_follow) >= 0.8 * len(seen) and len({x[0] for x in ok_follow}) >= 3,
        "C 텍스트 창 현재 줄이 읽는 문장을 따라간다", "맞음 %d / %d, 문장 %s" % (len(ok_follow), len(seen), sorted({x[0] for x in ok_follow})))
    chk(seen and all(x[4] != "text_panel" for x in seen[len(seen) // 4:]),
        "C 본문 칠은 읽기 강조(텍스트 창 칠이 덮지 않는다)", str([x[4] for x in seen[-3:]]))
finally:
    try:
        mw.read_aloud.stop()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
