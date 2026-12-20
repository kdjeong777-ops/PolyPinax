# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 드문 경우의 결함 (사진 보기 SOT §4.49·§4.49.6, 261211-248). 사진은 모두 만들어 낸다.

A. 지문 규칙이 바뀐 뒤 첫 찾기 때 정리함 기록이 잠겨 있어도, 풀린 다음 찾기에서 정한 묶음이 살아 있다
B. 하위 폴더를 잠깐 못 읽어도 그 폴더의 지문 캐시를 지우지 않는다 · 이름이 .JPG 인 HEIC 의 클라우드 사본도 '똑같은 파일'
C. '고른 사진끼리' 에서 지워 한 장만 남아도 적용 제외는 적용 제외로
D. 남길 사진이 밖에서 없어졌으면 마지막 한 장을 지우지 않는다 · 묶음이 풀려 혼자 남은 사진을 '0묶음' 이라 묻고 지우지 않는다
E. 손으로 체크한 제안 사진은 다른 사진을 남기기로 더해도 체크가 풀리지 않는다
"""
import os, shutil, sqlite3, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.environ.get("POLYPDF_SRC") or os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_simedge_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 가장자리", echo=False)
import numpy as np
from PIL import Image

fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
K, M, CK = Qt.Key, Qt.KeyboardModifier, Qt.CheckState
CS = M.ControlModifier | M.ShiftModifier
Y, N = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=20.0, rest=0.15):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > rest:
            return True
        time.sleep(0.004)
    return False


def shot(p, seed, k):
    r = np.random.RandomState(seed)
    im = Image.fromarray((r.rand(6, 8, 3) * 255).astype("uint8")).resize((640, 480), Image.Resampling.BICUBIC)
    im.resize((640 - 60 * k, 480 - 45 * k)).save(p, quality=92 - k)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simedge_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simedge_trash_"))
try:
    from viewer import photo_similar as ps, photo_similar_marks as pm
    from viewer import dbutil, photo_io
    nm = lambda r, g: sorted(Path(r.items[i].path).name for i in g)
    made, _fp = [], ps.fingerprint
    ps.fingerprint = lambda q: (made.append(Path(q).name), _fp(q))[1]

    # ── A ──
    h = tmp / "폰"; h.mkdir()
    for k in (1, 2):
        shot(h / "x.png", 40, 0) if k == 1 else None
        shutil.copy2(h / "x.png", h / ("h%d.heic" % k))
    (h / "x.png").unlink()
    ps.find(h)
    old = {h / ("h%d.heic" % k): (bytes([9, k]) * 8, bytes([7, k]) * 384) for k in (1, 2)}
    con = sqlite3.connect(ps.db_path())
    for f, (a1, b1) in old.items():
        con.execute("UPDATE fp SET ver=1, hash=?, tile=? WHERE key=?", (a1, b1, ps._key(f)))
    con.commit(); con.close()
    pm.save(pm.rows_for(pm.SKIP, [pm.key_of(*v) for v in old.values()]))
    busy, dbutil.BUSY_MS_BG = dbutil.BUSY_MS_BG, 200
    for s in ("-wal", "-shm"):
        if os.path.exists(str(pm.db_path()) + s):
            os.remove(str(pm.db_path()) + s)
    con = sqlite3.connect(pm.db_path(), isolation_level=None)      # 다른 프로그램이 파일을 통째로 쥔 동안
    con.execute("PRAGMA locking_mode=EXCLUSIVE"); con.execute("PRAGMA journal_mode=DELETE"); con.execute("BEGIN EXCLUSIVE")
    r = ps.find(h)
    st = r.marks_state
    con.rollback(); con.close()
    dbutil.BUSY_MS_BG = busy
    r = ps.find(h)
    sk = [nm(r, g) for g in pm.split(r.items, r.groups[1], r.marks)[2]]
    chk(st == pm.OFF and sk == [["h1.heic", "h2.heic"]], "A ★ 기록이 잠긴 사이 찾아도 정한 묶음을 잃지 않는다", (st, sk))
    made.clear(); ps.find(h)
    chk(not made, "A 옮긴 뒤에는 지문을 다시 만들지 않는다", made)

    # ── B ──
    d1, sub = tmp / "하나", tmp / "하나" / "안"
    sub.mkdir(parents=True)
    shot(d1 / "p1.jpg", 1, 0); shot(sub / "p2.jpg", 2, 0); shot(sub / "p3.jpg", 3, 0)
    ps.find(d1)
    real = os.scandir

    def deny(p="."):
        if Path(str(p)).name == "안":
            raise PermissionError(5, "거부")
        return real(p)
    os.scandir = deny
    try:
        r = ps.find(d1)
    finally:
        os.scandir = real
    made.clear(); ps.find(d1)
    chk(r.total == 1 and not made, "B ★ 못 읽은 폴더의 지문을 지우지 않는다", (r.total, made))
    (sub / "p3.jpg").unlink(); ps.find(d1)
    con = sqlite3.connect(ps.db_path()); n = con.execute("SELECT COUNT(*) FROM fp WHERE key LIKE '%p3.jpg'").fetchone()[0]; con.close()
    chk(n == 0, "B 정말 없어진 사진의 줄은 지운다")
    c1, c2 = d1 / "c1.jpg", d1 / "c2.jpg"
    shot(c1, 5, 0); shutil.copy2(c1, c2)
    ps.find(d1)
    con = sqlite3.connect(ps.db_path())                            # 클라우드에만 있는 사본의 지문은 옛 규칙의 것
    con.execute("UPDATE fp SET ver=1, hash=?, sha=(SELECT sha FROM fp WHERE key=?) WHERE key=?", (b"z" * 16, ps._key(c1), ps._key(c2)))
    con.execute("UPDATE fp SET sha='' WHERE key=?", (ps._key(c1),)); con.commit(); con.close()      # 이쪽 사본은 아직 내용을 읽지 않았다
    rc, mt = photo_io.cloud_only, int(os.stat(c2).st_ino)
    photo_io.cloud_only = lambda st: int(getattr(st, "st_ino", 0) or 0) == mt or int(st.st_mtime_ns) == 1_600_000_000_000_000_000
    os.utime(c2, ns=(1_600_000_000_000_000_000,) * 2)
    con = sqlite3.connect(ps.db_path()); con.execute("UPDATE fp SET mtime_ns=? WHERE key=?", (1_600_000_000_000_000_000, ps._key(c2))); con.commit(); con.close()
    r = ps.find(d1)
    photo_io.cloud_only = rc
    chk(["c1.jpg", "c2.jpg"] in [nm(r, g) for g in r.same], "B 이름이 .JPG 여도 클라우드 사본을 '똑같은 파일' 로", [nm(r, g) for g in r.same])

    # ── 창 ──
    d2 = tmp / "둘"; d2.mkdir()
    for s, n, seed in (("a", 4, 11), ("b", 3, 12), ("c", 2, 13), ("e", 3, 14)):
        for k in range(n):
            shot(d2 / ("%s%d.jpg" % (s, k + 1)), seed, k)
    boxes, sent = [], []
    for k in ("question", "warning"):
        setattr(QMessageBox, k, staticmethod(lambda *a, **kw: (boxes.append(a[2]), Y)[1]))
    QMessageBox.information = staticmethod(lambda *a, **k: (boxes.append(a[2]), QMessageBox.StandardButton.Ok)[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda q: (sent.append(Path(q).name), os.rename(q, str(trash / Path(q).name))))
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.open_folder(d2)
    pump(lambda: sum(1 for _ in bt._iter_file_nodes()) >= 12); pump(rest=.6)

    def open_(only=None):
        mw._photo_similar_dialog([str(d2 / x) for x in only] if only else None)
        w = mw._photo_similar
        pump(lambda: w.res is not None and not w._busy); pump()
        return w

    def at(w, name):
        """사진 이름 → 번호, 그 묶음 보이기."""
        i = next(k for k, it in enumerate(w.res.items) if Path(it.path).name == name)
        g = next((g for g in w.groups if i in g), None)
        if g is not None:
            w._go(w.groups.index(g)); pump()
        return i

    def box_(w, name, on=True):
        """사진 칸의 체크를 실제로 누른다."""
        i = at(w, name)
        row = next(w.lst_photos.item(r) for r in range(w.lst_photos.count()) if w.lst_photos.item(r).data(Qt.ItemDataRole.UserRole) == i)
        row.setCheckState(CK.Checked if on else CK.Unchecked); app.processEvents()

    def kill(w):
        boxes.clear(); sent.clear()
        QTest.mouseClick(w.btn_del, Qt.MouseButton.LeftButton)
        pump(lambda: not w._deleting); pump()
        return sorted(sent)

    # ── C ── a1·a2·a3 은 적용 제외, a4 는 새로 닮은 사진. a1·a4 만 골라 본다
    key = lambda n: pm.key_of(*_fp(str(d2 / n))[:2])
    pm.save(pm.rows_for(pm.SKIP, [key("a1.jpg"), key("a2.jpg"), key("a3.jpg")]))
    w = open_(["a1.jpg", "a4.jpg"])
    box_(w, "a4.jpg")
    got = kill(w)
    m = pm.load()[0]
    pump(lambda: len(pm.load()[0]) >= 3); m = pm.load()[0]
    chk(got == ["a4.jpg"] and m[key("a1.jpg")][0] == pm.SKIP and len({m[key("a%d.jpg" % k)][1] for k in (1, 2, 3)}) == 1,
        "C ★ 한 장만 남아도 적용 제외가 정리함으로 덮이지 않는다", (got, [m.get(key("a%d.jpg" % k)) for k in (1, 2, 3)]))
    w = open_()
    chk(any(len(g) == 3 for g in w.skips), "C 폴더 전체에서도 그 묶음은 적용 제외", [len(g) for g in w.skips])

    # ── E ──
    g = next(g for g in w.todo if Path(w.res.items[g[0]].path).name[0] == "e")
    top = Path(w.res.items[g[0]].path).name
    box_(w, top)
    w.set_keep(g, [g[1]], add=True); pump()
    chk(g[0] in w.checked and g[1] in w.kept and g[0] not in w.kept, "E ★ 손으로 체크한 제안 사진이 저절로 남기기로 바뀌지 않는다", (w.checked, w.kept))
    w._uncheck_all()

    # ── D ──
    g = next(g for g in w.todo if Path(w.res.items[g[0]].path).name[0] == "c")
    keep, last = (Path(w.res.items[i].path) for i in g)
    box_(w, last.name)
    os.rename(keep, trash / keep.name)                             # 다른 프로그램이 남길 사진을 지웠다
    got = kill(w)
    chk(not got and last.exists(), "D ★ 남길 사진이 없어졌으면 마지막 한 장을 지우지 않는다", (got, boxes))
    g = next(g for g in w.todo if Path(w.res.items[g[0]].path).name[0] == "b")
    fs = [Path(w.res.items[i].path) for i in g]
    for f in fs:
        box_(w, f.name)
    for f in fs[1:]:
        os.rename(f, trash / ("x" + f.name))
    got = kill(w)
    chk(not got and fs[0].exists() and not any("0묶음" in b for b in boxes), "D ★ 혼자 남은 사진을 '0묶음' 으로 묻고 지우지 않는다", (got, boxes))
    chk(not errs, "예외 없음", str(errs[:2]))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    for x in (tmp, trash):
        shutil.rmtree(x, ignore_errors=True)
    try:
        from viewer.settings_store import settings_dir
        own = settings_dir()
        if own.name == "polypdf_photo_simedge_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
