# -*- coding: utf-8 -*-
"""메인 스레드 폴더 훑기 둘 (261201-19, 응답성 SOT §6 '메뉴·고르기에서 폴더를 통째로 훑기') — 가짜 PDF·그림·임시 폴더만.

`os.walk` 를 **메인 스레드에서 부르면 1초 늦게**(네트워크·큰 폴더 모사) 바꿔 끼우고 실제 길을 부른다.
T 책갈피창 우클릭(실제 `_on_tree_context_menu`) — 메인 `os.walk` 0번·메뉴 < 0.8초(수정 전: 복사·이동 하위 메뉴마다 한 번 = 2번, 2초+)
  · 배경이 훑은 뒤 다음 메뉴의 대상 목록에 PDF 없는 하위 폴더도 나옴(종전 목록 그대로), 숨김·`__` 폴더는 없음
B 명함 [명함 사진으로 입력 ▸ 폴더째 입력](실제 `pick_read_folder`) — 메인 `os.walk` 0번·0.8초 안에 돌아옴(수정 전: 3번, 3초+)
  · 배경은 한 번만 훑고, 하위 폴더 물음(예/아니요)·넣는 파일은 종전 그대로, 빈 폴더는 '없습니다' 알림
"""
import os, sys, tempfile, time, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_folder_walk_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="folder_walk_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump_until(fn, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not fn():
        app.processEvents()
        time.sleep(0.02)
    return fn()


MAIN = threading.main_thread()
CALLS = {"main": 0, "bg": 0}
_real_walk = os.walk


def slow_walk(top, *a, **k):
    if threading.current_thread() is MAIN:
        CALLS["main"] += 1
        time.sleep(1.0)                              # 네트워크·큰 폴더 모사
    else:
        CALLS["bg"] += 1
    return _real_walk(top, *a, **k)


os.walk = slow_walk
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)

try:
    import fitz

    def mkpdf(p: Path):
        p.parent.mkdir(parents=True, exist_ok=True)
        d = fitz.open(); d.new_page().insert_text((40, 80), p.stem); d.save(str(p)); d.close()

    print("=== T 책갈피창 우클릭 — 폴더로 복사·이동 ===")
    root = TMP / "tree"
    for rel in ("r1.pdf", "sub_a/a1.pdf", "sub_a/deep/d1.pdf"):
        mkpdf(root / rel)
    (root / "비어있음").mkdir()                       # PDF 없는 하위 폴더 — 트리에 행이 없다
    (root / ".hidden").mkdir()
    (root / "__cache").mkdir()
    from viewer.widgets.bookmark_tree import BookmarkTree
    bt = BookmarkTree(); bt.resize(300, 700); bt.show(); app.processEvents()
    bt.load_folder(root); app.processEvents()
    bt.set_edit_mode(True); app.processEvents()
    QMenu.exec = lambda self, *a, **k: None
    files = list(bt._iter_file_nodes())
    target = files[0]
    bt.tree.scrollToItem(target); app.processEvents()
    bt.tree.clearSelection(); bt.tree.setCurrentItem(target)
    CALLS.update(main=0, bg=0)
    t0 = time.perf_counter()
    bt._on_tree_context_menu(bt.tree.visualItemRect(target).center())
    dt = time.perf_counter() - t0
    chk(CALLS["main"] == 0, "T 우클릭 메뉴를 만들 때 메인 os.walk 0번", "main=%d" % CALLS["main"])
    chk(dt < 0.8, "T 우클릭 메뉴 < 0.8초(느린 폴더 — 수정 전 2초+)", "%.2fs" % dt)
    pump_until(lambda: CALLS["bg"] >= 1 and not bt.__dict__.get("_subdir_busy"))
    chk(CALLS["bg"] == 1, "T 배경에서 한 번만 훑음(복사·이동 두 하위 메뉴가 나눠 씀)", "bg=%d" % CALLS["bg"])
    CALLS.update(main=0, bg=0)
    m = QMenu()
    sub = bt._add_transfer_submenu(m, "x", [target], False)
    labels = [a.text() for a in sub.actions()]
    chk(any("비어있음" in t for t in labels) and any("sub_a / deep" in t for t in labels),
        "T 배경이 훑은 뒤 대상 목록 — PDF 없는 하위 폴더·깊은 폴더도(종전 목록)", str(labels))
    chk(not any(".hidden" in t or "__cache" in t for t in labels), "T 숨김·__ 폴더는 목록에 없음", str(labels))
    chk(CALLS["main"] == 0, "T 다음 메뉴도 메인 os.walk 0번", "main=%d" % CALLS["main"])
    chk(all(d.is_dir() for d in bt._subfolders()) and len(bt._subfolders()) <= 200, "T _subfolders 폴더만·상한 200")
    pump_until(lambda: not bt.__dict__.get("_subdir_busy"))
    bt.load_folder(root / "sub_a"); app.processEvents()
    chk(all(str(d).startswith(str(root / "sub_a")) for d in bt._subfolders()), "T 다른 폴더를 열면 옛 루트 목록을 쓰지 않음",
        str(bt._subfolders()))
    pump_until(lambda: not bt.__dict__.get("_subdir_busy"))

    print("\n=== B 명함 사진으로 입력 — 폴더째 ===")
    ANS = {"q": QMessageBox.StandardButton.Yes}
    asked, infos = [], []
    QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), ANS["q"])[1])
    QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok)

    def jpg(path, color):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (120, 80), color).save(path, "JPEG", quality=90)

    from viewer.bizcard import store as S
    from viewer.widgets.bizcard_new_dialog import NewCardDialog
    cards = TMP / "cards"; cards.mkdir()
    db = TMP / "local" / "bizcard.db"
    S.BizcardStore(db).close()
    src = TMP / "scan"
    jpg(src / "가짜_a.jpg", (250, 250, 250))
    jpg(src / "sub" / "가짜_b.jpg", (20, 120, 220))
    jpg(src / "sub" / "deep" / "가짜_c.jpg", (200, 20, 60))
    dlg = NewCardDialog(None, db=db, folder=str(cards))
    CALLS.update(main=0, bg=0)
    t0 = time.perf_counter()
    started = dlg.pick_read_folder(str(src))
    dt = time.perf_counter() - t0
    chk(started is True and CALLS["main"] == 0, "B 폴더째 — 메인 os.walk 0번", "started=%s main=%d" % (started, CALLS["main"]))
    chk(dt < 0.8, "B 폴더 고른 뒤 곧바로 돌아옴(느린 폴더 — 수정 전 3초+)", "%.2fs" % dt)
    pump_until(lambda: not dlg.busy)
    names = sorted(os.path.basename(p) for p in dlg.read_files)
    chk(CALLS["bg"] == 1, "B 배경에서 한 번만 훑음", "bg=%d" % CALLS["bg"])
    chk(any("2개" in t for t in asked), "B 하위 폴더 개수를 물음(하위 2개)", str(asked))
    chk(names == ["가짜_a.jpg", "가짜_b.jpg", "가짜_c.jpg"], "B '예' 면 하위 폴더까지", str(names))

    ANS["q"] = QMessageBox.StandardButton.No
    src2 = TMP / "scan2"
    jpg(src2 / "가짜_d.jpg", (10, 120, 60))
    jpg(src2 / "deep" / "가짜_e.jpg", (90, 20, 160))
    dlg2 = NewCardDialog(None, db=db, folder=str(cards))
    dlg2.pick_read_folder(str(src2))
    pump_until(lambda: not dlg2.busy)
    chk(sorted(os.path.basename(p) for p in dlg2.read_files) == ["가짜_d.jpg"], "B '아니요' 면 그 폴더 바로 안의 것만", str(dlg2.read_files))

    empty = TMP / "empty"; empty.mkdir()
    infos.clear()
    dlg3 = NewCardDialog(None, db=db, folder=str(cards))
    dlg3.pick_read_folder(str(empty))
    pump_until(lambda: not dlg3.busy)
    chk(any("없습니다" in t for t in infos) and not dlg3.read_files and dlg3.btn_read.isEnabled(),
        "B 빈 폴더 — '없습니다' 알림·단추 다시 켜짐", str(infos))
finally:
    os.walk = _real_walk

print("\n" + ("ALL PASS" if not fails else "FAILED: %d — %s" % (len(fails), "; ".join(fails))))
sys.stdout.flush(); os._exit(1 if fails else 0)
