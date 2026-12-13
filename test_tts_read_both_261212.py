# -*- coding: utf-8 -*-
"""261211-90(영상·음성 SOT §1.12 '원문+번역문', 발표 SOT §6.8): 원문과 번역문을 줄마다 교차로 읽는다.

사용자 원문: "본 뷰어와 전체화면에서 원문과 번역문을 교차로 읽을 수 있게 추가해.(이번 릴리스에 넣어)"
실제 창·실제 단추(▾ 메뉴에서 고르기 → ▶)·실제 번역창(가짜 번역 엔진만)으로 본다.
  A 메뉴에 '원문+번역문' 이 있고 고르면 읽을 글이 바뀐다(본화면 단추·발표 띠와 같은 `make_read_button` 단추)
  B 줄마다 원문 → 그 줄 번역 → 다음 줄, 번역이 원문과 같은 줄은 원문만(한 번)
  C 읽는 동안 현재 줄 바탕이 원문 칸(원문 읽을 때) ↔ 번역창(번역 읽을 때)을 오간다, 멈추면 둘 다 칠하는 보통 꼴
  D 번역할 수 없으면(모델 없음) 줄마다 원문만 — 같은 줄을 두 번 읽지 않는다, 멈추지 않는다
  E 설정 저장 뒤 다시 띄운 창도 '원문+번역문'
수정 전 코드로 A 부터 실패(메뉴 항목이 없다)."""
import os, sys, tempfile, shutil, time, re

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_read_both_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []
BOTH = "원문+번역문"


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.3


class TimedTts:
    def __init__(self):
        self.said = []
        self.marks = []           # (글, 원문 칸 칠 수, 번역창 칠 수) — 말하기 시작한 그때
        self._until = 0.0
        self.probe = None

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append(text)
        if self.probe is not None:
            self.marks.append((text,) + tuple(self.probe()))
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


LINES = ["Page %d sentence 1 is here.", "Page %d sentence 2 is here.", "Table 2024 value.", "Page %d sentence 4 is here."]
root = tempfile.mkdtemp(prefix="polypdf_readboth_")
mw = None
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    for i in range(3):
        pg = d.new_page(width=595, height=842)
        for j, ln in enumerate(LINES):
            pg.insert_text((72, 110 + 40 * j), ln % (i + 1) if "%d" in ln else ln, fontsize=12)
    d.save(src); d.close()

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
            return text.replace("Page ", "[번역] Page ")      # 'Table …' 줄은 그대로 — 번역이 원문과 같은 줄

    offline_mt.Engine = FakeMt
    offline_mt.engine_importable = lambda: True
    _model_ok = {"v": True}
    offline_mt.model_ready = lambda pair=None: _model_ok["v"]

    import test_fixtures as _fx
    _fx.tts_sapi_only()
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    from viewer.widgets import read_aloud as _ra_mod
    mw = MainWindow(); mw.resize(1800, 1000); mw.show(); app.processEvents()
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    mw._load_main(HistoryItem(src, 0, "", "bookmark")); QTest.qWait(500)
    _fx.wait_main_open()
    m = mw.main_view
    ra = mw.read_aloud
    btn = mw.btn_read
    tp = mw.text_panel
    for a in btn.menu().actions():
        if a.isCheckable() and a.text() == "1회":
            a.trigger()
    app.processEvents()

    def labels(b):
        return [a.text() for a in b.menu().actions() if a.isCheckable()]

    def pick_src(label, b=btn):
        for a in b.menu().actions():
            if a.isCheckable() and a.text() == label:
                a.trigger(); app.processEvents()
                return True
        return False

    # ---- A ----
    chk(BOTH in labels(btn), "A 본화면 읽기 ▾ 메뉴에 '원문+번역문'", str(labels(btn)))
    other = _ra_mod.make_read_button(ra, None)            # 발표 띠 단추도 이 함수 하나(pres_read.attach)
    chk(BOTH in labels(other), "A 발표 띠와 같은 단추(make_read_button)에도 '원문+번역문'", str(labels(other)))
    chk(pick_src(BOTH) and ra.source == BOTH, "A 고르면 읽을 글이 '원문+번역문'", ra.source)
    other.menu().aboutToShow.emit()
    got = [a.text() for a in other.menu().actions() if a.isCheckable() and a.isChecked() and a.text() in ("원문", "번역문", BOTH)]
    chk(got == [BOTH], "A 다른 단추 메뉴 체크도 따라온다", str(got))
    _ra_mod.detach_read_button(other)

    def painted():
        return (len(tp.edit.extraSelections()), len(tp.tr_pane.view.extraSelections()))
    sapi.probe = painted

    def read(start, want, budget=10.0):
        if ra.is_active():
            ra.stop()
        sapi.said.clear(); sapi.marks.clear()
        m.go_to_page(start); QTest.qWait(200)
        t0 = time.time()
        btn.click(); app.processEvents()
        while time.time() - t0 < budget and ra.is_active():
            QTest.qWait(40)
            if len(sapi.said) >= want:
                break
        QTest.qWait(100)

    # ---- B·C ----
    read(0, 7)
    said = list(sapi.said)
    exp = ["Page 1 sentence 1 is here.", "[번역] Page 1 sentence 1 is here.",
           "Page 1 sentence 2 is here.", "[번역] Page 1 sentence 2 is here.",
           "Table 2024 value.",
           "Page 1 sentence 4 is here.", "[번역] Page 1 sentence 4 is here."]
    chk(said[:7] == exp, "B 줄마다 원문 → 그 번역, 번역이 같은 줄은 원문만", str(said[:8]))
    marks = list(sapi.marks)
    orig_ok = [mk for mk in marks if not mk[0].startswith("[번역]")]
    tr_ok = [mk for mk in marks if mk[0].startswith("[번역]")]
    chk(orig_ok and all(mk[1] >= 1 and mk[2] == 0 for mk in orig_ok),
        "C 원문을 읽는 동안 원문 칸에만 현재 줄 바탕", str(orig_ok[:3]))
    chk(tr_ok and all(mk[1] == 0 and mk[2] >= 1 for mk in tr_ok),
        "C 번역을 읽는 동안 번역창에만 현재 줄 바탕", str(tr_ok[:3]))
    ra.stop(); QTest.qWait(150)
    p = painted()
    chk(p[0] >= 1 and p[1] >= 1, "C 멈추면 원문 칸·번역창 둘 다 칠하는 보통 꼴", str(p))

    # ---- D ----
    _model_ok["v"] = False
    read(2, 4, budget=6.0)
    said = list(sapi.said)
    chk(said[:4] == ["Page 3 sentence 1 is here.", "Page 3 sentence 2 is here.", "Table 2024 value.", "Page 3 sentence 4 is here."],
        "D 번역할 수 없으면 줄마다 원문만(두 번 읽지 않음·멈추지 않음)", str(said[:6]))
    _model_ok["v"] = True
    ra.stop(); QTest.qWait(150)

    # ---- E ----
    mw.close(); app.processEvents(); QTest.qWait(200)
    mw2 = MainWindow(); mw2.show(); app.processEvents(); QTest.qWait(200)
    chk(mw2.read_aloud.source == BOTH, "E 다시 띄운 창도 '원문+번역문'", mw2.read_aloud.source)
    mw2.btn_read.menu().aboutToShow.emit()
    got = [a.text() for a in mw2.btn_read.menu().actions() if a.isCheckable() and a.isChecked() and a.text() in ("원문", "번역문", BOTH)]
    chk(got == [BOTH], "E 메뉴 체크도 '원문+번역문'", str(got))
    mw2.close()
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % e)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
