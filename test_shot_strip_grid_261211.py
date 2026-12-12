# -*- coding: utf-8 -*-
"""261211-71(스크린샷 SOT §4 · 디자인 SOT §2.8.2, 사용자 지시): 캡처창만 보일 때 썸네일이 줄을 바꿔 아래로 이어진다.

실제 `MainWindow` 를 시험 설정 폴더로 띄우고 보기 탭 단추와 같은 액션(`act_toggle_search`·`act_toggle_shot`)을 누른다:
G1. 검색 칸을 끄고 캡처창만 — 목록이 칸 높이를 거의 다 쓴다(종전: 한 줄 188px 에 머물고 아래가 빔)
G2. 썸네일이 여러 줄로 보인다 — 둘째·셋째 줄 카드가 목록 보이는 칸 안에 있다
G3. 창 폭을 줄이면 다시 흐른다 — 한 줄 카드 수가 줄고 같은 카드가 더 아래 줄로
G4. 검색 칸을 다시 켜면 한 줄 스트립(고정 높이)으로 돌아온다
G5. 상한 SHOT_MAX_LIMIT 장에서도 폭 바꿈 다시 배치가 가볍다(< 0.5초)
"""
import os, sys, time, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                                  # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_grid_%d" % os.getpid())
import modal_guard                                                       # §14.7.2-6
modal_guard.install(echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def rows_visible(L):
    """보이는 칸 안에 **다** 들어온 카드들의 서로 다른 줄(y) 수(살짝 걸친 줄은 세지 않는다)."""
    vp = L.viewport().rect()
    ys = set()
    for i in range(L.count()):
        r = L.visualItemRect(L.item(i))
        if r.isValid() and vp.contains(r):
            ys.add(r.top())
    return len(ys)


def per_row(L):
    y0 = L.visualItemRect(L.item(0)).top()
    return sum(1 for i in range(L.count()) if L.visualItemRect(L.item(i)).top() == y0)


root = Path(tempfile.mkdtemp(prefix="polypdf_shot_grid_"))
mw = None
try:
    pngs = []
    for i in range(24):
        p = root / f"s{i:02d}.png"
        im = QImage(200, 300, QImage.Format.Format_RGB32); im.fill(QColor(80 + i * 6, 60, 60)); im.save(str(p))
        pngs.append(p)
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1500, 1000); mw.show(); spin(0.4)
    S = mw.shot_strip
    L = S.list
    for p in pngs:
        S.add_item(str(p), kind="image", prepend=False)
    if not mw.act_toggle_shot.isChecked():
        mw.act_toggle_shot.trigger()
    if mw.act_toggle_search.isChecked():
        mw.act_toggle_search.trigger()                 # 보기 탭 '검색창' 끔 → 캡처창만
    spin(0.5)
    chk(S.isVisible() and not mw.search_tabs.isVisible(), "G0 캡처창만 보인다")
    room = S.height() - S.head_widget.height()
    chk(L.height() >= room - 30 and L.height() > S.CARD_H * 2, "G1 목록이 칸 높이를 다 쓴다",
        f"칸 {S.height()} · 머리 {S.head_widget.height()} · 목록 {L.height()}")
    nrows = rows_visible(L)
    chk(nrows >= 2, "G2 썸네일이 여러 줄로 보인다", f"보이는 줄 {nrows}")

    w0 = per_row(L)
    k = min(L.count() - 1, w0)                          # 첫 줄 바로 다음 카드
    y_before = L.visualItemRect(L.item(k)).top()
    sp = mw.splitter
    sizes = sp.sizes()
    idx = sp.indexOf(mw.right_panel)
    if idx >= 0 and sizes[idx] > 300:                   # 오른쪽 칸 폭을 줄인다(사용자가 손잡이를 끄는 것과 같이)
        give = sizes[idx] - max(S.CARD_W * 2 + 60, sizes[idx] // 2)
        sizes[idx] -= give
        sizes[0 if idx else 1] += give
        sp.setSizes(sizes)
    spin(0.4)
    w1 = per_row(L)
    chk(w1 < w0 and L.visualItemRect(L.item(k)).top() >= y_before, "G3 폭을 줄이면 다시 흐른다",
        f"한 줄 {w0}→{w1}, 카드 {k} y {y_before}→{L.visualItemRect(L.item(k)).top()}")

    mw.act_toggle_search.trigger()                      # 검색창 다시 켬 → 한 줄
    spin(0.4)
    chk(L.height() == S.CARD_H + 22 + 16 and S.maximumHeight() < 16777215, "G4 검색 칸을 켜면 한 줄 스트립으로",
        f"목록 {L.height()} 최대 {S.maximumHeight()}")

    # 상한 장수 다시 배치
    from viewer.widgets.strip import SHOT_MAX_LIMIT
    mw.act_toggle_search.trigger(); spin(0.3)
    S.set_max_items(SHOT_MAX_LIMIT)
    L.setUpdatesEnabled(False)
    n0 = L.count()
    for i in range(SHOT_MAX_LIMIT - n0):               # 카드 그림은 있는 카드를 복제(그림 그리기 시간은 재지 않는다)
        it_src = L.item(i % n0).clone()
        it_src.setData(S.DATA_PATH, str(root / f"virt{i}.png"))
        L.addItem(it_src)
    L.setUpdatesEnabled(True)
    spin(0.3)
    sizes = sp.sizes()
    sizes[idx] += 200
    sizes[0 if idx else 1] -= 200
    t0 = time.perf_counter()
    sp.setSizes(sizes)
    app.processEvents()
    L.doItemsLayout()
    dt = time.perf_counter() - t0
    chk(L.count() >= SHOT_MAX_LIMIT and dt < 0.5, f"G5 {SHOT_MAX_LIMIT}장에서 폭 바꿈 다시 배치 < 0.5초", f"n={L.count()} {dt:.3f}s")
finally:
    try:
        if mw is not None:
            mw.close()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else f"FAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
