# -*- coding: utf-8 -*-
"""261203-14(응답성 SOT §4.4 `SpotTermsWorker` 행): 배경에서 NLTK wordnet 을 처음 여는 동안에도 단어장 목록 휠이 서지 않는다.

지휘 세션 요청(2026-12-03, 사용자 '새 일로 맡겨'): 261203-12 때 잰 '단어장 목록 휠 하나 0.6~0.8초' 를 실측으로 원인을 정해 줄이기.
실측: 목록 배치가 아니라 같은 때 배경 `SpotTermsWorker` 가 여는 NLTK wordnet 이 원인 — NLTK 3.9 는 열 때 늘 WN3.0 대응표
(`map_wn`, OMW 다국어 표에만 쓰임)를 짓느라 4.4~5.5초 동안 파이썬 반복문으로 GIL 을 나눠 가졌고 휠 하나가 최장 0.89~1.01초 섰다.
고친 뒤 열기 1.7~2.1초, 열자마자 굴린 휠 최장 0.57~0.98초 → 0.26~0.67초(남은 것은 NLTK 본체 읽기와의 GIL 나눔).

실제 MainWindow · 실제 단어장 창 목록 뷰포트에 실제 휠(`QWheelEvent`)을, 실제 `SpotTermsWorker` 가 NLTK 를 여는 동안:
A 휠을 굴리는 동안 배경이 NLTK 를 처음 연다(겹침 확인)
B 그동안 휠 하나(처리 + 이벤트 돌리기)의 최장 < 1초(응답성 SOT §2 판정 — 시간은 기계에 따라 흔들려 고치기 전·뒤가
  겹친다: 0.57~0.98초 · 0.26~0.67초. 고치기 전 코드를 가려내는 것은 C)
C 열린 wordnet 은 WN3.0 대응표를 짓지 않았다(`map30` 없음) — 고치기 전 코드로 실패
D 영어 표제어·뜻 찾기는 그대로(`lemma_en('running')` = run, `synsets('pavement')` 있음)
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_study_nltk_bg_%d" % os.getpid())
import fitz
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "단어장 NLTK 배경", echo=False)   # 검사 작성 SOT §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


from viewer.study import vocab
try:
    import nltk  # noqa: F401
    from nltk.corpus import wordnet as _wn_probe  # noqa: F401
    _has_nltk = True
except Exception:
    _has_nltk = False
if not _has_nltk:
    print("SKIP - nltk 가 없다")
    print("\n=== ALL PASS ===")
    sys.stdout.flush()
    os._exit(0)

N_PAGES, N_WORDS = 3, 40


class FakeStore:
    def vocab_count(self, fkey):
        return 1

    def vocab_pages(self, fkey):
        return list(range(N_PAGES))

    def get_page_words(self, fkey, page):
        return []

    def get_page_dpi(self, fkey, page):
        return 0

    def get_page_study(self, fkey, page):
        return [{"lemma": "w%d_%02d" % (page, i), "lang": "eng", "level": "중급", "count": 1, "pos": i,
                 "definitions": [{"definition": "뜻 %d — 줄바꿈이 되도록 길게 쓴 설명 문장입니다 여러 줄로 감깁니다" % i,
                                  "source": "", "is_dict": False}] * 2,
                 "examples": [{"example": "An example sentence for word %d that is long enough to wrap." % i,
                               "source": "book"}]}
                for i in range(N_WORDS)]

    def __getattr__(self, name):
        return lambda *a, **k: None


root = tempfile.mkdtemp(prefix="polypdf_nltkbg_")
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    for i in range(N_PAGES):
        d.new_page().insert_text((72, 100), "page %d words" % (i + 1), fontsize=11)
    d.save(src); d.close()
    chk(vocab._WN_READY is None, "준비 — 이 프로세스에서 NLTK 를 아직 열지 않았다", str(vocab._WN_READY))
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fake = FakeStore()
    mw._study_get_store = lambda: fake
    mw._maybe_online_enrich = lambda *a, **k: None
    mw._enrich_rows_with_dict = lambda rows: rows
    mw._load_main(HistoryItem(src, 1, "", "bookmark")); fx.wait_main_open(mw)
    mw.right_panel.setVisible(True); mw.search_tabs.setVisible(True)
    if getattr(mw, "_panel_in_drawer", False) and not mw._drawer_open:
        mw._toggle_drawer()
    mw.search_tabs.setCurrentWidget(mw.study_panel)   # 단어장 창이 보이면 SpotTermsWorker 가 NLTK 를 배경에서 연다
    sp = mw.study_panel
    tree = sp.tree
    sb = tree.verticalScrollBar()
    t_end = time.perf_counter() + 10.0
    while tree.topLevelItemCount() == 0 and time.perf_counter() < t_end:
        pump(20)
    vp = tree.viewport()

    def wheel(dy):
        c = QPointF(vp.rect().center())
        QApplication.sendEvent(vp, QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                               Qt.ScrollPhase.NoScrollPhase, False))

    started_unready = vocab._WN_READY is None
    worst = 0.0
    n = 0
    t_end = time.perf_counter() + 25.0
    while time.perf_counter() < t_end:
        dy = -120 if sb.value() < sb.maximum() else 120
        if sb.value() >= sb.maximum():
            sb.setValue(sb.minimum())
        t0 = time.perf_counter()
        wheel(dy); app.processEvents()
        worst = max(worst, time.perf_counter() - t0)
        n += 1
        pump(30)
        if vocab._WN_READY is not None:
            break
    pump(200)
    chk(started_unready and vocab._WN_READY is True and n >= 5,
        "A 휠을 굴리는 동안 배경이 NLTK 를 처음 열었다", str((started_unready, vocab._WN_READY, n)))
    chk(worst < 1.0, "B 그동안 휠 하나의 최장 < 1초", "%.3f초 (휠 %d번)" % (worst, n))
    print("   (참고) 휠 %d번 · 최장 %.0fms" % (n, worst * 1000))
    from nltk.corpus import wordnet as wn
    chk(getattr(wn, "map30", "없음") is None, "C wordnet 을 열 때 WN3.0 대응표를 짓지 않았다", str(type(getattr(wn, "map30", None))))
    chk(vocab.lemma_en("running") == "run" and len(wn.synsets("pavement")) > 0,
        "D 영어 표제어·뜻 찾기는 그대로", str((vocab.lemma_en("running"), len(wn.synsets("pavement")))))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
