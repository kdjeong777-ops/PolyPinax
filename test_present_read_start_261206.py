# -*- coding: utf-8 -*-
"""261205-76: 발표 '본문 읽기' — 보이는 반쪽부터 읽기 · 우측 패널 현재 줄 = 읽는 문장이 걸친 줄 전부 (발표 SOT §6.8).

사용자 지시 "읽기시 현재 있는 페이지부터 읽도록 수정해 · 오른쪽 번역문의 읽는 위치 표시 범위가 원문의 표시 범위와 달라. 수정해."
결정(사용자): 보이는 반쪽 첫 문장부터(화면은 움직이지 않음) · 패널도 걸친 줄 전부 칠함.

실제 길로 — F5 길로 발표 창을 열고, 띠의 읽기 단추를 마우스로, 반쪽은 ↓ 키로.
S1. 상하 2분할 아래 반쪽에서 ▶ — 첫 문장이 아래 반쪽 첫 문장이고 반쪽은 아래 그대로(원문)
S2. 같은 자리에서 번역문으로 ▶ — 번역문도 아래 반쪽 첫 줄부터
S3. 위 반쪽에서 ▶ — 쪽 처음부터(종전 그대로)
S4. 우측 패널(텍스트) — 두 줄에 걸친 문장을 읽으면 패널이 두 줄을 모두 칠한다
S5. 우측 패널(번역) — 번역 칸도 두 줄 모두
수정 전 코드: S1·S2 는 쪽 처음부터 읽고 위 반쪽으로 돌아감, S4·S5 는 첫 줄 하나만 칠함.

261205-79(점검 261205-75 J1·J4 ④):
S6. 번역문 읽는 중 패널 ‹ 로 다른 쪽을 보면 기다리지 않고 읽는 쪽 다음 줄을 원문으로, › 로 돌아오면 다시 번역문
S7. 발표 읽기를 멈추면 본화면 단어장 창은 본화면 쪽으로 고친다(발표 쪽 번호가 아니라)
S8. 패널을 접은 채 번역문으로 읽는 중 색인이 끝나도 읽는 쪽 줄을 다시 받아 이어 읽음(261205-82, 점검 261205-81 J4 ①)
S9. 원문으로 물러설 때 읽을 것으로 만든 줄 다음부터(번역 문장 수로 자르면 빠짐 — J4 ②, 함수 단위)
수정 전 코드: S6 은 30초 기다림(원문이 오지 않음), S7 은 발표 쪽 번호로 고침.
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
QCoreApplication.setApplicationName("polypdf_present_read_start_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


SAY_S = 0.4


class TimedTts:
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


def blocks(view):
    return sorted({s.cursor.blockNumber() for s in view.extraSelections()})


class _Stop(Exception):
    pass


# 번역기 가짜 — 개발 폴더에 실제 모델이 있어도(검사 작성 SOT §14.7.2 #30)
from viewer.study import offline_mt


MT_DELAY = [0.03]                                    # S6 은 실제 모델처럼 느리게(줄마다)


class FakeMt:
    remember = True
    memory = None

    def loaded(self):
        return {"en-ko", "ko-en"}

    def unload(self):
        pass

    def translate_text(self, text, pair, terms=None):
        time.sleep(MT_DELAY[0])
        return "[번역] " + text


offline_mt.Engine = FakeMt
offline_mt.engine_importable = lambda: True
offline_mt.model_ready = lambda pair=None: True

root = tempfile.mkdtemp(prefix="polypdf_presreadstart_")
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    pg = d.new_page(width=595, height=842)               # 1쪽 — 위 반쪽 셋 · 아래 반쪽 둘
    for j, y in enumerate((110, 150, 190, 700, 740)):
        pg.insert_text((72, y), "Page 1 sentence %d is here." % (j + 1), fontsize=14)
    pg = d.new_page(width=595, height=842)               # 2쪽 — 첫 문장이 두 줄에 걸침
    pg.insert_text((72, 110), "Page 2 sentence 1 starts on this line and", fontsize=14)
    pg.insert_text((72, 150), "ends on the next one.", fontsize=14)
    pg.insert_text((72, 200), "Page 2 sentence 2 is short.", fontsize=14)
    pg.insert_text((72, 260), "Page 2 sentence 3 is short too.", fontsize=14)
    pg = d.new_page(width=595, height=842)               # 3쪽 — S6(패널이 아직 번역하지 않은 쪽)
    for k, y in enumerate((110, 170, 230, 290, 350, 410)):
        pg.insert_text((72, y), "Page 3 sentence %d is here." % (k + 1), fontsize=14)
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
        if a.isCheckable() and a.text() == "1회":
            a.trigger()
    app.processEvents()

    mw._open_presentation(); QTest.qWait(500)
    w = mw._present
    w.resize(1280, 720); QTest.qWait(200)
    btn = w.findChild(QToolButton, "pres_read")
    if btn is None:
        chk(False, "준비 — 띠 읽기 단추(261205-73)")
        raise _Stop()

    def press():
        w._show_topbar(); QTest.qWait(100)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))
        QTest.qWait(80)

    def pick_source(name):
        for a in btn.menu().actions():
            if a.isCheckable() and a.text() == name:
                a.trigger()
        app.processEvents()

    def to_bottom_half():
        w.set_split(True); w._go(0); QTest.qWait(250)
        w.setFocus(); QTest.keyClick(w, Qt.Key.Key_Down); QTest.qWait(250)
        return w._page_is_split() and w._page == 0 and w._split_half == 1

    # ---- S1: 아래 반쪽에서 ▶ (원문) ----
    chk(to_bottom_half(), "S1 준비 — 2분할 1쪽 아래 반쪽", "half=%s" % w._split_half)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said, 3.0)
    first = ps(sapi.said[0][1]) if ok else None
    QTest.qWait(150)
    chk(first == (0, 4), "S1 아래 반쪽 첫 문장부터 읽음", str([s for _t, s in sapi.said][:2]))
    chk(w._page == 0 and w._split_half == 1, "S1 화면은 아래 반쪽 그대로", "half=%s" % w._split_half)
    ra.stop(); QTest.qWait(150)

    # ---- S2: 아래 반쪽에서 ▶ (번역문) ----
    pick_source("번역문")
    chk(to_bottom_half(), "S2 준비 — 아래 반쪽")
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said, 8.0)
    first = sapi.said[0][1] if ok else ""
    QTest.qWait(150)
    chk("[번역]" in first and ps(first) == (0, 4), "S2 번역문도 아래 반쪽 첫 줄부터", repr(first))
    chk(w._split_half == 1, "S2 화면은 아래 반쪽 그대로", "half=%s" % w._split_half)
    ra.stop(); QTest.qWait(150)
    pick_source("원문")

    # ---- S3: 위 반쪽에서 ▶ — 쪽 처음부터 ----
    w.set_split(True); w._go(0); QTest.qWait(250)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said, 3.0)
    chk(ok and ps(sapi.said[0][1]) == (0, 1) and w._split_half == 0, "S3 위 반쪽이면 쪽 처음부터",
        str([s for _t, s in sapi.said][:2]))
    ra.stop(); QTest.qWait(150)

    # ---- S4·S5: 우측 패널 — 두 줄에 걸친 문장 ----
    w.set_split(False); w._go(1); QTest.qWait(250)
    w._show_topbar(); QTest.qWait(80)
    if not w._side_on:
        QTest.mouseClick(w._tb_side, Qt.MouseButton.LeftButton); QTest.qWait(200)   # 띠 '우측 패널' 켬
    w._side.set_pinned(True); QTest.qWait(400)                                      # 핀 고정 — 펼친 채
    w._hide_topbar(); QTest.qWait(100)
    chk(w._side.isVisible(), "S4 준비 — 우측 패널 펼침(핀 고정)")
    sp = w._side
    for kind, view, tag in (("text", sp.text_view, "S4 텍스트"), ("translate", sp.tr_pane.view, "S5 번역")):
        sp.set_kind(kind); QTest.qWait(300)
        sapi.said.clear()
        press()
        ok = wait_until(lambda: sapi.said and ps(sapi.said[0][1]) == (1, 1) and w._read_mark is not None, 6.0)
        QTest.qWait(250)
        nrow = len((w._side_rows.get((str(w._path), 1)) or []))
        chk(ok and nrow >= 4, tag + " 준비 — 2쪽 첫 문장 읽는 중·패널 줄이 줄마다", "rows=%d said=%s" % (
            nrow, [s for _t, s in sapi.said][:2]))
        got = blocks(view)
        chk(got == [0, 1], tag + " — 걸친 두 줄을 모두 칠함", str(got))
        ra.stop(); QTest.qWait(200)

    # ---- S6: 번역문 읽는 중 패널 ‹ → 바로 원문, › → 다시 번역문 ----
    pick_source("번역문")
    sp.set_kind("translate"); QTest.qWait(200)
    MT_DELAY[0] = 0.7                                 # 줄 하나 0.7초 — 패널을 넘길 때 읽는 쪽 번역이 아직 덜 됨
    w._go(2); QTest.qWait(250)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said and "[번역]" in sapi.said[0][1], 8.0)
    chk(ok and ps(sapi.said[0][1]) == (2, 1), "S6 준비 — 3쪽 번역문으로 읽기 시작", str([x for _t, x in sapi.said][:2]))
    QTest.mouseClick(sp._b_prev, Qt.MouseButton.LeftButton); QTest.qWait(60)    # 패널만 2쪽으로
    chk(sp.page() == 1 and w._page == 2 and ra._tr_wait is not None, "S6 준비 — 패널은 2쪽, 발표는 3쪽, 3쪽 번역 아직",
        (sp.page(), w._page, ra._tr_wait))
    t_away = time.time()
    ok = wait_until(lambda: any(t >= t_away and "[번역]" not in x for t, x in sapi.said), 3.0)   # 다음 줄(1문장 둘째 줄 포함) 원문
    away_said = [x for t, x in sapi.said if t >= t_away]
    chk(ok, "S6 패널이 다른 쪽을 보는 동안 읽는 쪽 다음 줄을 바로 원문으로(기다리지 않음)", str(away_said[:2]))
    QTest.mouseClick(sp._b_next, Qt.MouseButton.LeftButton); QTest.qWait(60)    # 패널이 읽는 쪽으로 돌아옴
    t_back = time.time()
    ok = wait_until(lambda: any(t >= t_back + SAY_S and "[번역]" in x for t, x in sapi.said), 8.0)
    chk(ok, "S6 패널이 읽는 쪽으로 돌아오면 다시 번역문", str([x for t, x in sapi.said if t >= t_back][:3]))
    order = [ps(x)[1] for _t, x in sapi.said if ps(x)[0] == 2]
    chk(order == sorted(order) and len(order) == len(set(order)), "S6 문장 차례 그대로(되풀이·건너뛰기 없음)", str(order))
    ra.stop(); QTest.qWait(200)
    MT_DELAY[0] = 0.03
    pick_source("원문")

    # ---- S7: 멈추면 본화면 단어장 창은 본화면 쪽으로 ----
    w._go(1); QTest.qWait(200)
    main_pg = mw.main_view.current_page()
    pages = []
    real_refresh = mw._refresh_study_panel
    mw._refresh_study_panel = lambda pg_: pages.append(int(pg_))
    mw._vocab_marks_on = lambda: True                 # 단어장 창이 보이고 본문강조가 켜진 것과 같게
    try:
        press()
        wait_until(lambda: ra.is_active() and sapi.said, 2.0)
        chk(w._page != main_pg, "S7 준비 — 발표 쪽과 본화면 쪽이 다름", (w._page, main_pg))
        pages.clear()
        press()                                       # ■
        QTest.qWait(150)
        chk(not ra.is_active() and pages and all(x == main_pg for x in pages),
            "S7 ■ 뒤 단어장 창 고침은 본화면 쪽", (pages, main_pg, w._page))
    finally:
        mw._refresh_study_panel = real_refresh
        del mw._vocab_marks_on

    # ---- S8: 패널을 접은 채 번역문으로 읽는 중 색인이 끝나도 읽는 쪽 줄을 다시 받아 이어 읽음 ----
    if ra.is_active():
        ra.stop(); QTest.qWait(150)
    w._show_topbar(); QTest.qWait(80)
    QTest.mouseClick(w._tb_side, Qt.MouseButton.LeftButton); QTest.qWait(300)   # 띠 '우측 패널' 끔 — 접힘
    w._hide_topbar(); QTest.qWait(80)
    chk(not w._side.isVisible(), "S8 준비 — 우측 패널 접힘")
    pick_source("번역문")
    MT_DELAY[0] = 0.5
    w._go(2); QTest.qWait(250)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said and "[번역]" in sapi.said[0][1], 8.0)
    chk(ok and w._read_side and ra._tr_wait is not None, "S8 준비 — 접힌 채 3쪽 번역문 읽는 중·번역 아직",
        (ok, w._read_side, ra._tr_wait))
    mw._pres_side_deferred = {(str(w._path), 2)}        # 색인 중 받은 쪽 — 색인이 끝나면 다시 받는다(발표 SOT §6.5)
    mw._pres_side_after_index()
    t_idx = time.time()
    ok = wait_until(lambda: sum(1 for t, x in sapi.said if t >= t_idx and "[번역]" in x) >= 2, 6.0)
    chk(ok, "S8 색인이 끝나도 읽는 쪽 줄을 다시 받아 번역문을 이어 읽음(30초 무음 없음)",
        str([x for t, x in sapi.said if t >= t_idx][:3]))
    ra.stop(); QTest.qWait(200)
    MT_DELAY[0] = 0.03
    pick_source("원문")

    # ---- S9: 원문으로 물러설 때 남은 단위 = 읽을 것으로 만든 줄 다음부터(문장 수로 자르지 않음) ----
    src_ = w._read_target.read_tr_source() if getattr(w, "_read_target", None) else None
    fn = getattr(ra, "_tr_orig_rest", None)
    if src_ is None or fn is None:
        chk(False, "S9 원문 물러서기 함수(_tr_orig_rest)", (src_ is not None, fn is not None))
    else:
        ra._sents = ["[번역] a.", "덧붙임 b.", "[번역] c.", "덧붙임 d."]     # 번역 두 줄 = 문장 넷(원문은 줄마다 하나)
        got = [u[0] for u in fn(2, src_, {"done": 2})]
        chk(got == ["Page 3 sentence %d is here." % k for k in range(3, 7)],
            "S9 원문 물러서기 = 3번째 줄부터(번역 문장 수로 자르지 않음)", got)
        ra._sents = []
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
