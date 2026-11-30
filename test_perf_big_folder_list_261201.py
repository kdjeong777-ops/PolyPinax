# -*- coding: utf-8 -*-
"""261201-6: 큰 폴더 목록을 그릴 때의 메인 정지 (응답성 SOT §4 ⑥·§4 ⑤ — 미결 위험 '큰 폴더 목록 수 초').

1.0.1 때 py-spy 가 본 `flow_layout.minimumSize`·`_visible_file_items` 는 지금 코드에서 0.00·0.02초였고, 다시 잰 범인은 아래 넷이었다
(오프스크린 MainWindow, PDF 3천 개·하위 폴더 60 — 수정 전 최장 1.4~1.7초, 1만 개 2.4초 → 수정 뒤 0.28초·0.44초).

S. 트리 보기 + '수정일 순' 정렬 계획(`_sorted_flat`·`_build_fill_plan`)이 3천 파일에서 0.4초 미만 — 수정 전 `_sort_stat` 의
   `getattr(self, "photo_sort_time", None)` 이 Qt 객체 속성 찾기 실패(한 번 약 0.1ms)라 파일마다 세 번, 0.9초 넘게 걸렸다. 사진 모드 값은 그대로 쓴다.
I. 파일 줄 아이콘(`_leaf_icon`)은 테마 색마다 한 번 그린다 — 같은 테마면 같은 그림, 테마를 바꾸면 새로(수정 전 줄마다 새로 그림)
T. 빠른 태그(`_apply_fast_tags` → `refresh_tag_labels(paths)`)는 바뀐 줄만 다시 칠하고 태그 파일을 다시 읽지 않는다(수정 전 모든 줄·디스크 읽기)
P. 목록 조사 캐시 연결(`_probe_info_cached`)이 잠겨 못 열리면 `PROBE_IDX_RETRY_S` 동안 다시 열지 않는다 — 보이는 줄마다 200ms 씩 쌓이지 않게
   (수정 전 줄마다 다시 열기). 색인이 아직 없으면(첫 실행) 기다리지 않고 다음 조회가 연다.
수정 전 코드는 S·I·T·P 가 실패한다(검사 작성 SOT §14.7.2).
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bigfolder_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
from pathlib import Path
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms=500, until=None):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)
        if until is not None and until():
            break


N = 3000
root = tempfile.mkdtemp(prefix="polypdf_bigfolder_")
try:
    import test_fixtures as _fx
    raw = Path(_fx.text_pdf()).read_bytes()
    for i in range(N):
        sub = os.path.join(root, "sub%03d" % (i // 50))
        os.makedirs(sub, exist_ok=True)
        with open(os.path.join(sub, "논문 %05d.pdf" % i), "wb") as f:
            f.write(raw)

    from viewer.widgets.bookmark_tree import BookmarkTree as B
    bt = B(); bt.resize(380, 700); bt.show(); spin(150)
    bt.set_probe_paused(True)                       # 목록 조사(파일 열기)는 이 검사 밖
    bt.set_tree_view(True)
    i_mt = bt._sort_combo.findData(B.SORT_MTIME)
    bt._sort_combo.setCurrentIndex(i_mt)
    done = []
    bt.filesListed.connect(lambda: done.append(1))
    bt.load_folder(root)
    spin(20000, until=lambda: bool(done) and not bt._fill_plan)
    chk(bool(done) and len(bt._pdfs_flat) == N, "전제 — 3천 파일 목록이 다 찼다", "%d" % len(bt._pdfs_flat))

    # ── S 정렬 계획 ─────────────────────────────────────────────────────
    best = 9.0
    for _ in range(3):                              # 바쁜 기계(동시 검사)에서 한 번 튐을 덜 탄다 — 가장 빠른 값
        t = time.perf_counter()
        plan = bt._build_fill_plan(bt._sorted_flat())
        best = min(best, time.perf_counter() - t)
    print("   정렬 계획 %.3f초" % best)
    chk(len(plan) == N and best < 0.4, "S 트리 + 수정일 순 정렬 계획 3천 파일 < 0.4초", "%.3f초" % best)
    bt.photo_sort_time = lambda p: 5.0 if p.endswith("00007.pdf") else 1.0
    bt.__dict__["_photo"] = True
    try:
        chk(bt._sort_stat(Path(root, "sub000", "논문 00007.pdf"))[1] == 5.0, "S 사진 모드 '수정일 순' 값은 그대로 쓴다")
    finally:
        bt.__dict__["_photo"] = False
        del bt.photo_sort_time
    chk(bt._sort_stat(Path(root, "sub000", "논문 00007.pdf"))[1] != 5.0, "S PDF 모드는 파일 시각")

    # ── I 줄 아이콘 ─────────────────────────────────────────────────────
    from viewer import theme
    a, b2 = bt._leaf_icon(), bt._leaf_icon()
    chk(a.cacheKey() == b2.cacheKey(), "I 같은 테마면 줄 아이콘을 다시 그리지 않는다")
    _orig_dark = theme.is_dark
    theme.is_dark = lambda: not _orig_dark()
    try:
        c = bt._leaf_icon()
    finally:
        theme.is_dark = _orig_dark
    chk(c.cacheKey() != a.cacheKey(), "I 테마 색이 바뀌면 새로 그린다")

    # ── T 바뀐 줄만 ─────────────────────────────────────────────────────
    from viewer.tag_store import TagStore
    bt._tags = TagStore(os.path.join(root, "tags.json"))
    one = str(Path(root, "sub001", "논문 00060.pdf"))
    bt._tags.set_auto(one, ["보고서"])
    called, loads = [], []
    _orig_apply, _orig_load = B._apply_tag_label, TagStore._load
    B._apply_tag_label = lambda self, it, p: (called.append(p), _orig_apply(self, it, p))[1]
    TagStore._load = lambda self: (loads.append(1), _orig_load(self))[1]
    try:
        bt.refresh_tag_labels([one])
    except TypeError:                               # 수정 전 — 바뀐 파일을 받지 못한다(모든 줄·디스크 읽기)
        bt.refresh_tag_labels()
    finally:
        B._apply_tag_label, TagStore._load = _orig_apply, _orig_load
    chk(called == [one], "T 바뀐 줄만 다시 칠한다", "%d줄" % len(called))
    chk(not loads, "T 태그 파일을 디스크에서 다시 읽지 않는다", "%d번" % len(loads))
    it = next(x for x in bt._iter_file_nodes() if x.data(0, B.DATA_FILE) == one)
    chk("보고서" in it.text(0), "T 그 줄에 태그 꼬리가 붙는다", it.text(0))
    import ast
    src = Path(os.path.dirname(os.path.abspath(__file__)), "viewer", "app.py").read_text(encoding="utf-8-sig")
    fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "_apply_fast_tags")
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "refresh_tag_labels"]
    chk(calls and all(n.args for n in calls), "T 빠른 태그(`_apply_fast_tags`)는 바뀐 파일만 넘긴다")
    bt.close(); spin(100)

    # ── P 잠긴 색인 다시 열기 ───────────────────────────────────────────
    from viewer.app import MainWindow
    import viewer.indexer as _ix
    import sqlite3

    class _Fake:
        PROBE_IDX_RETRY_S = getattr(MainWindow, "PROBE_IDX_RETRY_S", 3.0)
    fk = _Fake()
    fk._db_path = Path(root, "index.db")
    fk._db_path.write_bytes(b"")                    # 색인 파일은 있다(배경이 쓰는 중)
    opens = []
    _orig_init = _ix.PdfIndex.__init__

    def _locked(self, *a, **k):
        opens.append(1)
        raise sqlite3.OperationalError("database is locked")
    _ix.PdfIndex.__init__ = _locked
    try:
        f = MainWindow._probe_info_cached.__get__(fk)
        for k in range(30):                         # 보이는 줄 30개
            f(str(Path(root, "x%d.pdf" % k)), 1, 1.0)
    finally:
        _ix.PdfIndex.__init__ = _orig_init
    chk(len(opens) == 1, "P 잠겨 못 연 뒤 보이는 줄마다 다시 열지 않는다", "%d번" % len(opens))
    fk2 = _Fake()
    fk2._db_path = Path(root, "none", "index.db")   # 색인이 아직 없다(첫 실행)
    f2 = MainWindow._probe_info_cached.__get__(fk2)
    f2("a.pdf", 1, 1.0)
    fk2._db_path.parent.mkdir(exist_ok=True)        # 수정 전 코드는 UI 연결이 폴더·색인을 이미 만들었다
    _ix.PdfIndex(fk2._db_path).close()
    f2("a.pdf", 1, 1.0)
    chk(getattr(fk2, "_probe_idx", None) is not None, "P 색인이 생기면 곧바로 다음 조회가 연다")
    try:
        fk2._probe_idx.close()
    except Exception:
        pass
finally:
    spin(100)
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)                 # 창 검사 — Qt 소멸 때의 크래시가 판정을 덮지 않게(검사 작성 SOT §14.7)
