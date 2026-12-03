# -*- coding: utf-8 -*-
"""261203-12(단어장 SOT §11.7): 단어장 목록 끝에서 휠 → 앞·뒤 쪽(텍스트 창과 같은 공용 도우미 `EdgeWheelPager`).

사용자 지시(2026-12-03): "단어장에서 스크롤하여 위/아래 페이지로 이동할 수 있도록 해. 방법은 텍스트창의 스크롤과 동일하게 적용해".

실제 MainWindow · 단어장 창 목록 뷰포트에 실제 휠(`QWheelEvent`)로(단어 자료는 가짜 저장소 — 5쪽, 쪽마다 단어 40개):
A 맨 위에서 끝까지 굴린 흐름은 계속 굴려도 넘기지 않는다
B 쉬고 한 칸 → 다음 단어 쪽, 첫 단어를 고름
C 넘긴 흐름의 남은 휠은 버린다(새 쪽 목록 맨 위 그대로)
D 맨 위에서 쉬고 위로 한 칸 → 앞 단어 쪽, 마지막 단어를 고름
E Ctrl+휠로는 넘기지 않는다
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
QCoreApplication.setApplicationName("polypdf_study_wheel_%d" % os.getpid())
import fitz
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "단어장 휠", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


N_PAGES, N_WORDS = 5, 40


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
                 "definitions": [{"definition": "뜻 %d" % i, "source": "", "is_dict": False}], "examples": []}
                for i in range(N_WORDS)]

    def __getattr__(self, name):
        return lambda *a, **k: None


root = tempfile.mkdtemp(prefix="polypdf_studywheel_")
try:
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    for i in range(N_PAGES):
        d.new_page().insert_text((72, 100), "page %d words" % (i + 1), fontsize=11)
    d.save(src); d.close()
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fake = FakeStore()
    mw._study_get_store = lambda: fake
    mw._maybe_online_enrich = lambda *a, **k: None
    mw._enrich_rows_with_dict = lambda rows: rows
    mw._load_main(HistoryItem(src, 1, "", "bookmark")); fx.wait_main_open(mw); pump(300)
    mw.right_panel.setVisible(True); mw.search_tabs.setVisible(True); pump(200)
    if getattr(mw, "_panel_in_drawer", False) and not mw._drawer_open:
        mw._toggle_drawer(); pump(300)
    mw.search_tabs.setCurrentWidget(mw.study_panel); pump(600)
    sp = mw.study_panel
    tree = sp.tree
    sb = tree.verticalScrollBar()
    mv = mw.main_view

    def first_lemma():
        return tree.topLevelItem(0).data(0, sp.DATA_LEMMA) if tree.topLevelItemCount() else ""

    def cur_lemma():
        return sp.current_lemma() or ""

    # 손의 시계 — 만든 휠에는 OS 시각(timestamp)이 없어(0) 도우미의 검사용 시계를 쓴다. 칸 사이 30ms, 쉼 400ms.
    #   처리 시각으로 재면 메인이 잠깐 선 틈(261203-12 때 배경 NLTK 첫 열기로 휠 하나 0.6~1초, 261203-14 에 고침)이
    #   쉼으로 보여 흐름이 갈린다 — 실제 앱은 OS 시각으로 잰다
    vt = [1000.0]
    sp._pager.clock = lambda: vt[0]

    def rest():
        vt[0] += 400.0
        pump(50)

    def wheel(dy, mods=Qt.KeyboardModifier.NoModifier):
        vt[0] += 30.0
        vp = tree.viewport(); c = QPointF(vp.rect().center())
        QApplication.sendEvent(vp, QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                                               Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False))
        app.processEvents()

    chk(mv.current_page() == 1 and first_lemma().startswith("w1_"), "준비 — 2쪽 단어 목록", str((mv.current_page(), first_lemma())))
    chk(sb.maximum() > sb.minimum(), "준비 — 목록에 스크롤할 자리", str((sb.minimum(), sb.maximum())))

    # ── A 끝까지 굴린 흐름은 넘기지 않는다 ──
    sb.setValue(sb.minimum()); rest()
    for _ in range(300):
        if sb.value() >= sb.maximum():
            break
        wheel(-120); pump(30)
    for _ in range(20):
        wheel(-120); pump(30)
    chk(sb.value() >= sb.maximum() and mv.current_page() == 1, "A 끝에 닿게 한 흐름은 계속 굴려도 쪽을 넘기지 않는다",
        str((sb.value(), sb.maximum(), mv.current_page())))

    # ── B·C 쉬고 한 칸 → 다음 단어 쪽, 남은 휠은 버림 ──
    rest()
    for _ in range(8):                               # 한 흐름 — 첫 칸에 넘기고 나머지는 남은 휠(손의 시계로 0.24초, 상한 0.8초 안)
        wheel(-120); pump(30)
    pump(100)
    chk(mv.current_page() == 2 and first_lemma().startswith("w2_"), "B 쉬고 한 칸 → 다음 단어 쪽(3쪽)",
        str((mv.current_page(), first_lemma())))
    chk(cur_lemma() == "w2_00", "B 다음 쪽은 첫 단어를 고른다", cur_lemma())
    chk(sb.value() <= sb.minimum(), "C 넘긴 흐름의 남은 휠은 버린다 — 새 목록 맨 위 그대로", str(sb.value()))

    # ── D 맨 위에서 위로 → 앞 단어 쪽 ──
    sb.setValue(sb.minimum()); rest()
    wheel(+120); pump(100)
    chk(mv.current_page() == 1 and first_lemma().startswith("w1_"), "D 맨 위에서 쉬고 위로 한 칸 → 앞 단어 쪽(2쪽)",
        str((mv.current_page(), first_lemma())))
    chk(cur_lemma() == "w1_%02d" % (N_WORDS - 1), "D 앞 쪽은 마지막 단어를 고른다", cur_lemma())

    # ── E Ctrl+휠 ──
    rest()
    sb.setValue(sb.minimum()); rest()
    wheel(+120, Qt.KeyboardModifier.ControlModifier); pump(100)
    chk(mv.current_page() == 1, "E Ctrl+휠로는 넘기지 않는다", str(mv.current_page()))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
