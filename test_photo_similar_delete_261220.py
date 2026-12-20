# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 지운 뒤 새로 고침과 결과 알림 (사진 보기 SOT §4.49, 261211-220). 사진은 모두 만들어 낸다.

사용자 보고: '체크한 사진 지우기' 뒤에도 목록·썸네일이 그대로. 원인 — 보내는 동안(느린 휴지통) 폴더 감시가 책갈피창 목록을 통째로 다시 만들어
들고 있던 줄이 죽고 `_take_node` 에서 예외로 끊겼다(앱 오류 기록으로 확인). 종전 검사는 휴지통을 순간에 끝내 감시가 끼어들 틈이 없었다.

A. 느린 휴지통(장마다 잠깐) + 실제 폴더 감시 — 예외 없이, 책갈피창·썸네일 줄·이 창의 묶음·사진 줄이 모두 바뀐 **뒤에** 결과 창
B. 남은 사진이 1장인 묶음은 빠지고, 고른 묶음이 없어지면 바로 아래(위쪽 묶음도 함께 없어져도), 아래가 없으면 위
C. 지우는 동안 목록이 정말로 다시 만들어져도(줄이 모두 죽어도) 끝까지 간다
D. 일부 실패 — 실패한 사진은 체크된 채 남고 결과 창 하나에 까닭, 확인 창에서 [아니요] 면 아무 말 없음
E. 하위 폴더 사진 · 모두 없어지면 빈 안내 · 지우기 직후 바로 또 지우기 · 사진을 다시 읽지 않음
F. 사진 300장 한꺼번에 — 메인 최장 정지 < 1초
수정 전 코드로는 A·B 가 실패한다.
"""
import os, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_simdel_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 지우기", echo=False)
import numpy as np
from PIL import Image

fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
U = Qt.ItemDataRole.UserRole


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=20.0, rest=0.2):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > rest:
            return True
        time.sleep(0.004)
    return False


def scene(seed, w=400, h=300):
    r = np.random.RandomState(seed)
    return Image.fromarray((r.rand(6, 8, 3) * 255).astype("uint8")).resize((w, h), Image.Resampling.BICUBIC)


def fill(d, k, n=3, seed=0):
    d.mkdir(parents=True, exist_ok=True)
    im = scene(seed + k)
    for j in range(n):
        im.resize((400 - 30 * j, 300 - 22 * j)).save(d / ("g%02d_%d.jpg" % (k, j)), quality=90)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simdel_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simdel_trash_"))
try:
    d1 = tmp / "하나"
    for k in range(6):
        fill(d1, k, 5 if k == 0 else 3)
    fill(d1 / "하위", 7)
    boxes, yes = [], [QMessageBox.StandardButton.Yes]
    snap = [lambda: None]
    note = lambda kind, ret: staticmethod(lambda *a, **k: (boxes.append((kind, a[2], snap[0]())), ret if not callable(ret) else ret())[1])
    QMessageBox.question = note("q", lambda: yes[0])
    QMessageBox.information = note("i", QMessageBox.StandardButton.Ok)
    QMessageBox.warning = note("w", QMessageBox.StandardButton.Ok)
    import viewer.widgets.bookmark_tree as _btm
    slow, locked, hook = [0.0], set(), [None]

    def to_trash(p):
        if Path(p).name in locked:
            raise ValueError("잠긴 시험 파일")
        os.rename(p, str(trash / ("%s_%d" % (Path(p).name, len(os.listdir(trash))))))
        if hook[0]:
            hook[0]()
        time.sleep(slow[0])

    _btm._trash_fn = lambda: to_trash
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)

    tree = lambda: sorted(os.path.basename(str(it.data(0, bt.DATA_FILE))) for it in bt._iter_file_nodes())
    disk = lambda d: sorted(p.name for p in d.rglob("*.jpg"))

    def open_find(d):
        mw.open_folder(d)
        pump(lambda: len(tree()) == len(disk(d)))
        pump(rest=1.2)                                                 # 폴더 감시의 첫 지문까지
        mw._photo_similar_dialog()
        pump(lambda: mw._photo_similar.res is not None and mw._photo_similar.folder == str(d) and not mw._photo_similar._busy)
        return mw._photo_similar

    dlg = open_find(d1)
    name = lambda i: os.path.basename(dlg.res.items[i].path)
    shown = lambda: sorted(name(dlg.lst_photos.item(r).data(U)) for r in range(dlg.lst_photos.count()))
    gname = lambda: [name(g[0])[:3] for g in dlg.groups]
    strip = lambda: sorted(os.path.basename(str(p)) for p in mw._photo_strip_widget()._paths)
    snap[0] = lambda: (tree(), shown(), gname())
    delete = lambda: (QTest.mouseClick(dlg.btn_del, Qt.MouseButton.LeftButton), pump())
    pick = lambda k: (dlg.lst_groups.setCurrentIndex(dlg.model.index(k)), pump())
    if not dlg.btn_del.isVisible():
        dlg.show()
    chk(len(dlg.groups) == 7, "준비 — 일곱 묶음", str(gname()))
    reads = []
    from viewer import photo_similar as ps
    _fp = ps.fingerprint
    ps.fingerprint = lambda p: (reads.append(p), _fp(p))[1]

    # ── A·B ── 앞의 둘과 넷째를 통째 정리, 커서는 넷째 — 감시(0.3초)가 끼어들게 장마다 0.25초
    slow[0] = .25
    order = gname()
    for k in (0, 1, 3):
        dlg.model.setData(dlg.model.index(k), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    pick(3)
    n = len(dlg.checked)
    before = disk(d1)
    boxes.clear(); errs.clear()
    delete()
    left = disk(d1)
    chk(len(left) == len(before) - n and not errs, "A 느린 휴지통 + 폴더 감시 — 예외 없이 모두 지운다", str(errs))
    last = boxes[-1] if boxes else ("", "", None)
    chk(last[0] == "i" and "3묶음" in last[1] and "%d장" % n in last[1], "A 결과 창 — 묶음 수·장수·크기", str([b[:2] for b in boxes]))
    chk(last[2] is not None and last[2][0] == left and last[2][2] == [order[k] for k in (2, 4, 5, 6)], "A 결과 창이 뜰 때 목록은 이미 새로 고쳐져 있다", str(last[2]))
    chk(tree() == left and strip() == left, "A 책갈피창·썸네일 줄도 같다", "%d %d %d" % (len(tree()), len(strip()), len(left)))
    chk(name(dlg._current_group()[0])[:3] == order[4] and shown() and shown()[0][:3] == order[4], "B 고른 묶음이 없어지면 바로 아래 묶음", "%s %s" % (order, gname()))
    pump(rest=1.5)
    chk(tree() == left, "A 감시가 뒤늦게 다시 읽어도 그대로")
    # 맨 아래를 지우면 위로
    slow[0] = 0
    pick(len(dlg.groups) - 1); up = gname()[-2]
    dlg.check_group(dlg._current_group(), True); delete()
    chk(name(dlg._current_group()[0])[:3] == up, "B 아래가 없으면 위 묶음", "%s %s" % (up, gname()))

    # ── C ── 보내는 도중 목록을 정말로 다시 만든다
    d2 = tmp / "둘"
    for k in range(4):
        fill(d2, k, 3, 50)
    dlg = open_find(d2)
    once = []

    def rebuild():
        if not once:
            once.append(1)
            poke.go.emit()                                             # 배경 스레드 → 메인

    from PyQt6.QtCore import QObject, pyqtSignal

    class Poke(QObject):
        go = pyqtSignal()

    poke = Poke(); poke.go.connect(lambda: bt.refresh())
    hook[0], slow[0] = rebuild, .3
    pick(0); dlg.check_group(dlg._current_group(), True)
    errs.clear(); boxes.clear(); delete(); hook[0], slow[0] = None, 0
    pump(lambda: tree() == disk(d2), 8)
    chk(once and not errs and len(disk(d2)) == 10 and tree() == disk(d2) and len(dlg.groups) == 3, "C 지우는 동안 목록이 다시 만들어져도 끝까지", "%s %s %s" % (errs, len(tree()), gname()))

    # ── D ──
    g = dlg._current_group()
    bad = name(g[1]); locked.add(bad)
    dlg.check_group(g, True); boxes.clear(); delete()
    chk(bad in disk(d2) and [name(i) for i in dlg.checked] == [bad] and bad in shown(), "D 실패한 사진은 체크된 채 남는다", str([name(i) for i in dlg.checked]))
    res = [b for b in boxes if b[0] != "q"]
    chk(len(res) == 1 and res[0][0] == "w" and "1장" in res[0][1] and bad in res[0][1], "D 결과와 까닭을 창 하나에", str([b[:2] for b in boxes]))
    locked.clear()
    yes[0] = QMessageBox.StandardButton.No; boxes.clear(); was = disk(d2); delete()
    chk(disk(d2) == was and [b[0] for b in boxes] == ["q"] and len(dlg.checked) == 1, "D 확인 창에서 [아니요] — 그대로, 다른 말 없음", str([b[:2] for b in boxes]))
    yes[0] = QMessageBox.StandardButton.Yes
    # ── E ── 지우고 바로 또 — 감시가 다시 읽는 중이라 '목록에 없다' 가 되지 않게
    boxes.clear()
    QTest.mouseClick(dlg.btn_del, Qt.MouseButton.LeftButton)
    while dlg.groups and len(boxes) < 30:
        dlg.check_group(dlg.groups[0], True)
        QTest.mouseClick(dlg.btn_del, Qt.MouseButton.LeftButton)
    pump()
    chk(len(disk(d2)) == 4 and not any("목록에 없어" in b[1] for b in boxes), "E 쉬지 않고 이어 지우기", "%s %s" % (disk(d2), [b[1] for b in boxes if b[0] != "q"][-1:]))
    chk(not dlg.groups and not dlg.lst_photos.count() and "없습니다" in dlg.lbl_info.text(), "E 모두 정리하면 빈 안내", dlg.lbl_info.text())
    chk(not [p for p in reads if os.sep + "하나" + os.sep in p], "E 지운 뒤 사진을 다시 읽지 않는다", str(len(reads)))
    dlg = open_find(d1)
    sub = next(k for k, g in enumerate(dlg.groups) if os.sep + "하위" + os.sep in dlg.res.items[g[0]].path) if any(os.sep + "하위" + os.sep in dlg.res.items[g[0]].path for g in dlg.groups) else -1
    if sub >= 0:
        pick(sub); dlg.check_group(dlg._current_group(), True); delete()
        chk(len(disk(d1 / "하위")) == 1 and tree() == disk(d1), "E 하위 폴더 사진")

    # ── F ──
    d3 = tmp / "셋"
    for k in range(100):
        fill(d3, k, 4, 300)
    dlg = open_find(d3)
    dlg._check_all()
    n = len(dlg.checked)
    gap, last = [0.0], [time.perf_counter()]

    def beat():
        t = time.perf_counter(); gap[0] = max(gap[0], t - last[0]); last[0] = t

    tm = QTimer(); tm.setInterval(10); tm.timeout.connect(beat)
    last[0] = time.perf_counter(); tm.start(); errs.clear()
    delete(); tm.stop()
    chk(n >= 290 and len(disk(d3)) == 400 - n and tree() == disk(d3) and not errs, "F 한꺼번에 %d장" % n, str(errs[:2]))
    chk(gap[0] < 1.0, "F 최장 정지 < 1초", "%.2f" % gap[0])
    print("   %d장 지우기 · 최장 정지 %.0f ms" % (n, gap[0] * 1000))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    for d in (tmp, trash):
        shutil.rmtree(d, ignore_errors=True)
    try:
        from viewer.settings_store import settings_dir
        own = settings_dir()
        if own.name == "polypdf_photo_simdel_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
