# -*- coding: utf-8 -*-
"""261205-87(점검 261205-86 C2·C7·C8, 발표 SOT §10·§6.5 '메인 계산·보관'·'창 수명'): 발표 창 보관 상한.

실제 발표 창으로:
  T 왼쪽 썸네일 패널을 끝까지 내려도 그린 아이콘이 본문 썸네일과 같은 상한(`ThumbsList.ICON_KEEP_MAX`) 안
  L 파일을 바꾸면 줄 높이 캐시 `_avg_lh_cache` 를 비움(키에 파일이 없어 다른 파일 같은 쪽이면 앞 파일 값)
  V 단어 표시 자료 `_vocab_data` 는 최근 `SIDE_KEEP_PAGES` 쪽만(보이는 쪽은 남김)
  K 창을 닫으면 읽기 번역 출처 `_side_raw` 도 비움
  O 겹침 상한은 상수 `OVERLAP_MAX` 하나 — 생성·`set_overlap_pct` 가 같이 씀
  C 한 파일 안에서 400쪽을 넘겨도 줄 높이 캐시는 `AVG_LH_KEEP` 개 이하·지금 쪽은 남음(261207-7, 점검 261205-99 F6)
수정 전 코드로 T·L·V·K·O 실패(261205-87), C 실패(261207-7 — 400개)."""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261206mem")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "발표 보관 상한", echo=False)
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.01)


root = tempfile.mkdtemp(prefix="presmem261206_")
try:
    big = os.path.join(root, "big.pdf")
    d = fitz.open()
    for i in range(400):
        d.new_page(width=595, height=842).insert_text((60, 80), "page %d" % (i + 1), fontsize=30)
    d.save(big); d.close()
    small = os.path.join(root, "small.pdf")
    d = fitz.open()
    for i in range(3):
        d.new_page(width=595, height=842).insert_text((60, 80), "small %d" % i)
    d.save(small); d.close()

    from viewer.widgets import presentation as P
    from viewer.widgets.presentation import PresentationWindow
    from viewer.widgets.thumbs_list import PageThumbs as ThumbsList
    from viewer.widgets.pres_side_panel import SIDE_KEEP_PAGES

    w = PresentationWindow(big, 0, None)
    w.resize(1280, 720); w.show(); spin(0.4)

    # ---- T: 썸네일 패널 끝까지 ----
    tp = w._thumb_panel
    tp.slide_in(); spin(0.3)
    sb = tp.list.verticalScrollBar()
    chk(sb.maximum() > 0 and tp.list.count() == 400, "T 준비 — 400쪽 썸네일 패널", (sb.maximum(), tp.list.count()))
    v = 0
    while v < sb.maximum():
        v = min(sb.maximum(), v + max(1, sb.pageStep()))
        sb.setValue(v); app.processEvents()
    spin(0.2)
    n_icon = sum(1 for i in range(tp.list.count()) if not tp.list.item(i).icon().isNull())
    chk(0 < n_icon <= ThumbsList.ICON_KEEP_MAX, "T 끝까지 내려도 그린 아이콘 ≤ 상한 %d" % ThumbsList.ICON_KEEP_MAX, n_icon)
    last = tp.list.item(tp.list.count() - 1)
    chk(not last.icon().isNull(), "T 보이는 끝 쪽 아이콘은 그려져 있음")
    sb.setValue(0); app.processEvents(); spin(0.1)
    chk(not tp.list.item(0).icon().isNull(), "T 돌아오면 다시 그림")

    # ---- V: 단어 표시 자료 상한 ----
    w._vocab_on = True
    w._vocab_resolver = lambda path, pg: {"marks": [], "tips": {}}
    for i in range(60):
        w._vocab_data[("other.pdf", i)] = None
    w._vocab_load()
    cur = (str(w._path), int(w._page))
    chk(len(w._vocab_data) <= SIDE_KEEP_PAGES and cur in w._vocab_data,
        "V 단어 표시 자료는 최근 %d 쪽만·보이는 쪽은 남김" % SIDE_KEEP_PAGES, (len(w._vocab_data), cur in w._vocab_data))
    w._vocab_on = False

    # ---- C: 한 파일 안 줄 높이 캐시 상한 ----
    keep = getattr(P, "AVG_LH_KEEP", 64)
    w._avg_lh_cache = {}
    for p in range(400):
        w._page = p
        w._avg_line_height_screen()
    chk(len(w._avg_lh_cache) <= keep and any(k[0] == 399 for k in w._avg_lh_cache),
        "C 400쪽을 넘겨도 줄 높이 캐시 ≤ %d·지금 쪽은 남음" % keep, len(w._avg_lh_cache))
    w._page = 0

    # ---- L: 파일 바꾸면 줄 높이 캐시 비움 ----
    w._avg_lh_cache = {(0, 1.0): 123.0}
    w._switch_file(small, False); spin(0.2)
    chk(not w._avg_lh_cache or (0, 1.0) not in w._avg_lh_cache or w._avg_lh_cache[(0, 1.0)] != 123.0,
        "L 파일을 바꾸면 줄 높이 캐시를 비움", w._avg_lh_cache)

    # ---- O: 겹침 상한 상수 하나 ----
    mx = getattr(P, "OVERLAP_MAX", None)
    chk(mx is not None, "O 겹침 상한 상수 OVERLAP_MAX")
    if mx is not None:
        w.set_overlap_pct(90)
        chk(abs(w._overlap_frac - mx) < 1e-9, "O set_overlap_pct 가 OVERLAP_MAX 로 자름", w._overlap_frac)
        w2 = PresentationWindow(small, 0, None, overlap_pct=90)
        chk(abs(w2._overlap_frac - mx) < 1e-9, "O 생성 인자도 OVERLAP_MAX 로 자름", w2._overlap_frac)
        w2.close(); spin(0.1)

    # ---- K: 닫으면 _side_raw 도 비움 ----
    w._side_raw[("x.pdf", 0)] = [{"text": "a"}]
    w.close(); spin(0.2)
    chk(not w._side_raw, "K 창을 닫으면 _side_raw 비움", len(w._side_raw))
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7 — Qt 소멸 단계 충돌을 피한다
