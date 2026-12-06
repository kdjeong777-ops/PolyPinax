# -*- coding: utf-8 -*-
"""261205-45: 읽기 중 다른 쪽으로 **여러 번** 넘긴 뒤에도 마지막에 넘긴 쪽부터 읽는다 (영상·음성 SOT §1.3).

사용자 보고: "읽기 중 다른 페이지로 여러번 넘어간 후 읽기가 안되. 읽기 중 다른 페이지로 넘어가면, 해당 다른 페이지
부터 읽어야 하는데 읽기가 멈춰."

실제 길로 — 창을 띄우고 단추로 읽기를 시작한 뒤 본문의 쪽을 넘긴다(쪽 넘김 키 이벤트 + go_to_page).
엔진 둘 다 본다: SAPI 모양(가짜, 말하는 시간이 있다)·자연 음성(`NeuralReader` + 느린 가짜 합성·가짜 재생).
"""
import os, sys, tempfile, shutil, time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_read_flip_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.7          # 가짜 SAPI 한 문장 말하는 시간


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


SYNTH_S = 0.35       # 가짜 자연 음성 한 조각 합성 시간(배경 일꾼 스레드)
PLAY_S = 0.6         # 가짜 재생 한 조각 시간


class SlowSynth:
    sample_rate = 44100

    def load(self):
        pass

    def unload(self):
        pass

    def generate(self, text, lang="ko", sid=0, steps=4, speed=1.0):
        time.sleep(SYNTH_S)
        return ("T:" + text).encode("utf-8")


class TimedPlayer:
    def __init__(self):
        self.fed = []
        self._until = 0.0

    def feed(self, pcm):
        self.fed.append((time.time(), pcm.decode("utf-8")[2:]))
        self._until = max(self._until, time.time()) + PLAY_S

    def busy(self):
        return time.time() < self._until

    def stop(self):
        self._until = 0.0

    def played_s(self):
        return 0.0

    def written_s(self):
        return 0.0


PAGES = 10
root = tempfile.mkdtemp(prefix="polypdf_readflip_")
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    for i in range(PAGES):
        pg = d.new_page(width=595, height=842)
        for j in range(5):
            pg.insert_text((72, 110 + 40 * j), "Page %d sentence %d is here." % (i + 1, j + 1), fontsize=12)
    d.save(src); d.close()

    from viewer.app import MainWindow
    from viewer.study import tts_engine, neural_tts
    import test_fixtures as _fx
    _fx.tts_sapi_only()
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1800, 1000); mw.show(); app.processEvents()
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    mw._load_main(HistoryItem(src, 0, "", "bookmark")); QTest.qWait(800)
    _fx.wait_main_open()
    m = mw.main_view
    ra = mw.read_aloud
    btn = mw.btn_read
    chk(m.current_file() is not None and ra._page_count() == PAGES, "준비 — %d쪽 PDF" % PAGES,
        "page_count=%s" % ra._page_count())
    for a in btn.menu().actions():
        if a.isCheckable() and a.text() == "전체":
            a.trigger()
    app.processEvents()

    import re as _re

    def page_of(text):
        mm = _re.search(r"Page (\d+)", text or "")
        return int(mm.group(1)) - 1 if mm else None

    def flip(seq):
        """[(쪽, 기다림ms)] — 쪽이 'key' 면 쪽 넘김 키(실제 키 이벤트), 숫자면 그 쪽으로."""
        t_last = time.time()
        for p, w in seq:
            t_last = time.time()
            if p == "key":
                m.view.setFocus(); QTest.keyClick(m.view, Qt.Key.Key_PageDown)
            else:
                m.go_to_page(p)
            QTest.qWait(w)
        return t_last

    def run(name, said_of, seq):
        """1쪽에서 읽기 시작 → seq 대로 넘김 → 마지막에 본 쪽부터 읽고 이어 가는지."""
        if ra.is_active():
            ra.stop()
        m.go_to_page(0); QTest.qWait(200)
        btn.click(); app.processEvents()
        QTest.qWait(900)
        chk(ra.is_active() and said_of(), "%s — 읽기 시작" % name, str(said_of()[-1:] if said_of() else ""))
        t_flip = flip(seq)                    # 마지막으로 넘긴 때부터 잰다(디바운스 250ms 포함)
        target = m.current_page()
        chk(target != 0 or seq[-1][0] == 0, "%s — 쪽이 넘어갔다" % name, "지금 %d쪽" % (target + 1))
        first_t = None
        got = []
        while time.time() - t_flip < 6.0:
            QTest.qWait(50)
            got = [(t, s) for t, s in said_of() if t >= t_flip - 0.05]
            on_target = [t for t, s in got if page_of(s) == target]
            if on_target and first_t is None:
                first_t = on_target[0] - t_flip
            if first_t is not None and len([1 for t, s in got if page_of(s) == target]) >= 3:
                break
        n_target = len([1 for t, s in got if page_of(s) == target])
        chk(first_t is not None and first_t < 1.5,
            "%s — 마지막에 넘긴 %d쪽 첫 소리가 1.5초 안에" % (name, target + 1),
            "첫 소리 %s초, 넘긴 뒤 읽은 것 %s" % (None if first_t is None else round(first_t, 2),
                                         [s for t, s in got][:6]))
        chk(ra.is_active() and n_target >= 3, "%s — 그 쪽을 이어 읽는다(멈추지 않는다)" % name,
            "active=%s 그 쪽 문장 %d개" % (ra.is_active(), n_target))
        other = [s for t, s in got if t > t_flip + 0.4 and page_of(s) not in (target, target + 1)]   # 디바운스 뒤
        chk(not other, "%s — 넘긴 뒤에는 버린 쪽 문장을 읽지 않는다" % name, str(other[:4]))
        ra.stop(); QTest.qWait(200)

    SEQ_SLOW = [(2, 400), (4, 400), (6, 400), (3, 400), (8, 400)]           # 디바운스(250ms)보다 느린 넘김 다섯 번
    SEQ_FAST = [(2, 80), (4, 80), (6, 80), (7, 400), (5, 120), (8, 60), (2, 60), (6, 30)]   # 빠른 넘김 섞어서
    SEQ_KEY = [("key", 300), ("key", 300), ("key", 120), ("key", 120), ("key", 400), ("key", 100)]
    SEQ_BACK = [(3, 400), (0, 80)]                                         # 넘겼다가 읽던 쪽으로 곧 돌아옴

    print("=== SAPI 모양 ===")
    said_sapi = lambda: sapi.said
    run("SAPI 느린 넘김", said_sapi, SEQ_SLOW)
    run("SAPI 빠른 넘김", said_sapi, SEQ_FAST)
    run("SAPI 쪽 넘김 키", said_sapi, SEQ_KEY)
    run("SAPI 갔다가 돌아옴", said_sapi, SEQ_BACK)

    print("=== 번역문으로 읽기(§1.12) ===")
    from viewer.study import offline_mt
    ROW_S = 0.25                          # 가짜 번역 한 줄 시간(번역창 일꾼 스레드)
    tr_done = []                          # (시각, 원문)

    class FakeMt:
        """번역창 일꾼이 쓰는 엔진 자리 — '[번역] 원문' 을 준다."""
        remember = True
        memory = None

        def loaded(self):
            return {"en-ko", "ko-en"}

        def unload(self):
            pass

        def translate_text(self, text, pair, terms=None):
            time.sleep(ROW_S)
            tr_done.append((time.time(), text))
            return text.replace("Page ", "[번역] Page ")   # 문장마다 표시(한 줄에 여러 문장이어도)

    offline_mt.Engine = FakeMt
    offline_mt.engine_importable = lambda: True
    _model_ok = {"v": True}
    offline_mt.model_ready = lambda pair=None: _model_ok["v"]
    tp = mw.text_panel

    def pick_src(label, b=btn):
        for a in b.menu().actions():
            if a.isCheckable() and a.text() == label:
                a.trigger(); app.processEvents()
                return True
        return False

    chk(pick_src("번역문") and ra.source == "번역문", "번역문 — ▾ 메뉴에서 고르면 읽을 글이 바뀐다", ra.source)
    bs = getattr(mw, "_read_btns", [btn])
    for i, b in enumerate(bs):
        b.menu().aboutToShow.emit()
        got = [a.text() for a in b.menu().actions() if a.isCheckable() and a.isChecked() and a.text() in ("원문", "번역문")]
        chk(got == ["번역문"], "번역문 — %d번 창 단추 메뉴 체크가 따라온다" % (i + 1), str(got))

    def read_tr(name, start, budget=8.0):
        if ra.is_active():
            ra.stop()
        sapi.said.clear(); tr_done.clear()
        m.go_to_page(start); QTest.qWait(200)
        t0 = time.time()
        btn.click(); app.processEvents()
        while time.time() - t0 < budget:
            QTest.qWait(50)
            mine = [s for t, s in sapi.said if page_of(s) == start]
            if len(mine) >= 5:
                break
        return t0

    _bs = {"n": 0}
    _orig_bs = ra._build_spans

    def _count_bs():
        _bs["n"] += 1
        return _orig_bs()
    ra._build_spans = _count_bs                     # 261205-57(M7): 번역문이면 원문 낱말 맞춤을 하지 않는다
    t0 = read_tr("번역문", 2)
    ra._build_spans = _orig_bs
    chk(_bs["n"] == 0, "번역문 — 줄이 늘 때마다 원문 낱말 맞춤(_build_spans)을 하지 않는다(261205-57 M7)", str(_bs))
    said = [s for t, s in sapi.said]
    on_page = [s for s in said if page_of(s) == 2]
    chk(mw.search_tabs.currentWidget() is tp and tp.translate_enabled() and tp.tr_pane.isVisible(),
        "번역문 — 읽기를 누르면 텍스트 창 번역이 켜진다(번역창은 보일 때만 번역)",
        "탭=%s 번역=%s" % (mw.search_tabs.currentWidget() is tp, tp.translate_enabled()))
    chk(len(on_page) >= 5 and all(s.startswith("[번역]") for s in on_page),
        "번역문 — 그 쪽 번역 글을 읽는다", str(said[:6]))
    chk(on_page[:5] == ["[번역] Page 3 sentence %d is here." % k for k in range(1, 6)],
        "번역문 — 줄 차례대로", str(on_page[:5]))
    first_say = next((t for t, s in sapi.said if s.startswith("[번역]")), None)
    last_tr = max([t for t, s in tr_done if "Page 3" in s] or [0])
    chk(first_say is not None and first_say < last_tr,
        "번역문 — 쪽 번역이 다 끝나기 전에 앞 줄부터 읽기 시작(첫 소리를 빨리)",
        "첫 소리 %.2f초 · 마지막 줄 번역 %.2f초" % ((first_say or 0) - t0, last_tr - t0))
    chk(not [s for s in said if page_of(s) == 2 and not s.startswith("[번역]")],
        "번역문 — 번역을 기다리는 동안 원문을 읽지 않는다", str(said[:3]))

    # 읽는 중 쪽을 넘기면 그 쪽 번역문부터(§1.3 과 같은 길)
    tf = flip([(6, 300)])
    t_end = time.time() + 6
    while time.time() < t_end:
        QTest.qWait(50)
        if len([1 for t, s in sapi.said if t > tf and page_of(s) == 6]) >= 2:
            break
    after = [s for t, s in sapi.said if t > tf + 0.4]
    chk(after and all(s.startswith("[번역]") and page_of(s) == 6 for s in after[:2]),
        "번역문 — 읽는 중 넘긴 쪽의 번역문부터", str(after[:3]))
    ra.stop(); QTest.qWait(200)

    # 261205-57(M8): 싣는 중 알림 글이 달라도(다른 화면 언어) 종류 값 loading 이면 기다린다 — 원문으로 빠지지 않는다
    pane = tp.tr_pane
    pane.status_text = lambda: "Loading translation model…"
    pane.status_kind = lambda: "loading"
    read_tr("싣는 중", 5)
    said = [s for t, s in sapi.said if page_of(s) == 5]
    del pane.status_text
    del pane.status_kind
    chk(len(said) >= 3 and all(s.startswith("[번역]") for s in said),
        "번역문 — 싣는 중 알림은 글이 아니라 상태 값으로 판정(원문으로 빠지지 않는다, 261205-57 M8)", str(said[:4]))
    ra.stop(); QTest.qWait(200)

    # 번역할 수 없으면(모델 없음) 원문으로 읽고 상태 줄에 까닭
    _model_ok["v"] = False
    msgs = []
    _orig_show = mw.status.showMessage
    mw.status.showMessage = lambda t, *a: (msgs.append(t), _orig_show(t, *a))[1]
    read_tr("모델 없음", 4, budget=6.0)
    said = [s for t, s in sapi.said if page_of(s) == 4]
    chk(len(said) >= 3 and not any(s.startswith("[번역]") for s in said),
        "번역 모델 없음 — 원문으로 읽는다(멈추지 않는다)", str(said[:3]))
    chk(any("원문으로 읽습니다" in x for x in msgs), "번역 모델 없음 — 상태 줄에 까닭", str([x for x in msgs if "번역" in x][:2]))
    mw.status.showMessage = _orig_show
    _model_ok["v"] = True
    ra.stop(); QTest.qWait(200)

    # 원문으로 되돌리기
    chk(pick_src("원문") and ra.source == "원문", "원문 — 다시 고르면 원문")
    read_tr("원문", 1, budget=5.0)
    said = [s for t, s in sapi.said if page_of(s) == 1]
    chk(len(said) >= 3 and not any(s.startswith("[번역]") for s in said), "원문 — 번역 글을 읽지 않는다", str(said[:3]))
    ra.stop(); QTest.qWait(200)

    print("=== 자연 음성(느린 합성) ===")
    nr = neural_tts.NeuralReader(mw, synth_factory=SlowSynth, player_factory=TimedPlayer)
    nr.available = lambda: True
    mw._neural_reader = nr
    tts_engine.reader_for = lambda _mw: nr
    said_nr = lambda: (nr._player.fed if nr._player is not None else [])
    run("자연 음성 느린 넘김", said_nr, SEQ_SLOW)
    run("자연 음성 빠른 넘김", said_nr, SEQ_FAST)
    run("자연 음성 쪽 넘김 키", said_nr, SEQ_KEY)
    run("자연 음성 갔다가 돌아옴", said_nr, SEQ_BACK)
    nr.shutdown()
    # 261205-57(L7): 만들던 지난 세대 조각이 늦게 와도 새 세대가 다시 청한 같은 글을 또 합성하지 않는다
    gen_calls = []

    class CountSynth(SlowSynth):
        def generate(self, text, *a, **k):
            gen_calls.append(text)
            return SlowSynth.generate(self, text, *a, **k)
    nr2 = neural_tts.NeuralReader(mw, synth_factory=CountSynth, player_factory=TimedPlayer)
    k1 = nr2._request("같은 글은 한 번만 합성한다.", "ko")
    QTest.qWait(int(SYNTH_S * 1000 * 0.4))
    nr2.stop()
    nr2._request("같은 글은 한 번만 합성한다.", "ko")
    t_end = time.time() + 5
    while time.time() < t_end and (k1 in nr2._pending or k1 not in nr2._cache):
        QTest.qWait(30)
    QTest.qWait(int(SYNTH_S * 1000 * 2))
    chk(len(gen_calls) == 1 and nr2._order.count(k1) == 1 and k1 not in nr2._pending,
        "자연 음성 — 지난 세대 조각 뒤 같은 글을 다시 합성하지 않고 차례에 한 번만(261205-57 L7)",
        "합성 %d번 · 차례 %d번 · 대기 %s" % (len(gen_calls), nr2._order.count(k1), k1 in nr2._pending))
    nr2.shutdown()
    # 설정 기억 — 번역문으로 두고 창을 닫으면(설정 저장) 다시 띄운 창도 번역문
    ra.source = "번역문"
    mw.close(); app.processEvents(); QTest.qWait(200)
    mw2 = MainWindow(); mw2.show(); app.processEvents(); QTest.qWait(200)
    chk(mw2.read_aloud.source == "번역문", "다시 띄움 — 읽을 글(번역문)이 복원된다", mw2.read_aloud.source)
    mw2.btn_read.menu().aboutToShow.emit()
    got = [a.text() for a in mw2.btn_read.menu().actions() if a.isCheckable() and a.isChecked() and a.text() in ("원문", "번역문")]
    chk(got == ["번역문"], "다시 띄움 — 메뉴 체크도 번역문", str(got))
    mw2.close()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # Qt 소멸 단계 충돌을 피한다(MainWindow 검사 관례)
