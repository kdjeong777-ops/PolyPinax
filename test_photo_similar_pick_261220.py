# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 여러 장을 고르면 고른 사진끼리만 (사진 보기 SOT §4.49, 261211-241). 사진은 모두 만들어 낸다.

A. 모듈 — 고른 것만 견줌(여러 폴더·사진 아닌 파일·없어진 파일·같은 경로 두 번), 다른 사진의 지문 캐시를 지우지 않고 다음에 다시 쓴다
B. 정한 묶음 — 일부만 골라 봐도 정리함·적용 제외가 그대로, 옛 지문으로 정한 묶음도 풀리지 않는다
C. 책갈피창 — 실제 고르기 + 우클릭 메뉴: 여러 장이면 장수가 적힌 글과 고른 사진끼리, 한 장·고르지 않은 사진이면 폴더 전체
D. 창 — '고른 사진 N장', 하위 폴더 체크 흐림, [폴더 전체에서 찾기], 다른 것을 골라 다시 부르면 새 목록, 닮은 것이 없으면 분명히
E. 이름 변경·지움 뒤 [다시 찾기] 는 바뀐 목록으로
F. 썸네일 줄 — 실제 Ctrl+클릭 + 메뉴, 동영상이 섞이면 뺀 수를 알림
G. 찾는 중에 다른 것으로 다시 부르면 앞의 것을 멈추고 새것을 찾는다
"""
import os, shutil, sqlite3, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QPoint, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_simsel_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 고른 것만", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simsel_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simsel_trash_"))
try:
    from viewer import photo_similar as ps, photo_similar_marks as pm
    d1, d2 = tmp / "하나", tmp / "둘"
    d1.mkdir(); d2.mkdir()
    for s, n, seed in (("a", 3, 1), ("b", 3, 2), ("c", 2, 3)):
        for k in range(n):
            shot(d1 / ("%s%d.jpg" % (s, k + 1)), seed, k)
    shot(d2 / "a9.jpg", 1, 3)
    (d1 / "m.mp4").write_bytes(b"0" * 200)
    P = lambda *n: [str(d1 / x) for x in n]
    nm = lambda r, g: sorted(Path(r.items[i].path).name for i in g)
    made, _fp = [], ps.fingerprint
    ps.fingerprint = lambda q: (made.append(Path(q).name), _fp(q))[1]

    # ── A ──
    full = ps.find(d1); n0 = len(made); made.clear()
    chk(n0 == 8 and len(full.groups[1]) == 3, "A 폴더 전체", str((n0, len(full.groups[1]))))
    r = ps.find(d1, only=P("a1.jpg", "a3.jpg", "b1.jpg", "a1.jpg", "m.mp4", "없다.jpg"))
    chk(r.total == 3 and r.other == 1 and [nm(r, g) for g in r.groups[1]] == [["a1.jpg", "a3.jpg"]] and not made, "A 고른 것만 — 같은 경로는 한 번, 동영상은 뺀 수로, 지문은 캐시에서", str((r.total, r.other, made)))
    made.clear(); ps.find(d1)
    chk(not made, "A ★ 고른 것만 본 뒤에도 폴더 전체의 지문이 캐시에 남는다", str(made))
    r = ps.find(d1, only=P("a1.jpg") + [str(d2 / "a9.jpg")])
    chk([nm(r, g) for g in r.groups[1]] == [["a1.jpg", "a9.jpg"]] and made == ["a9.jpg"], "A 폴더가 섞인 목록", str(made))
    made.clear(); ps.find("", only=P("b1.jpg", "b2.jpg") + [str(d2 / "a9.jpg")])
    chk(not made, "A 여러 폴더의 지문도 다시 쓴다", str(made))

    # ── B ──
    key = {x: pm.key_of(*_fp(str(d1 / x))[:2]) for x in ("a1.jpg", "a2.jpg", "a3.jpg", "b1.jpg", "b2.jpg", "b3.jpg")}
    pm.save({**pm.rows_for(pm.SKIP, [key["a1.jpg"], key["a2.jpg"], key["a3.jpg"]]), **pm.rows_for(pm.DONE, [key["b1.jpg"], key["b2.jpg"], key["b3.jpg"]])})
    m0 = pm.load()[0]
    r = ps.find(d1, only=P("a1.jpg", "a2.jpg", "b1.jpg", "c1.jpg", "c2.jpg"))
    t, dn, sk = pm.split(r.items, r.groups[1], r.marks)
    chk([nm(r, g) for g in t] == [["c1.jpg", "c2.jpg"]] and [nm(r, g) for g in sk] == [["a1.jpg", "a2.jpg"]] and [nm(r, g) for g in dn] == [["b1.jpg"]], "B 정한 묶음은 고른 일부만 봐도 정한 대로")
    chk(pm.load()[0] == m0, "B 기록은 바뀌지 않는다")
    h = [d1 / "h1.heic", d1 / "h2.heic"]
    q = np.random.RandomState(40)
    Image.fromarray((q.rand(6, 8, 3) * 255).astype("uint8")).resize((640, 480), Image.Resampling.BICUBIC).save(tmp / "h.png")
    for f in h:
        shutil.copy2(tmp / "h.png", f)
    ps.find(d1)
    old = {f: (bytes([9, i]) * 8, bytes([7, i]) * 384) for i, f in enumerate(h)}      # 옛 규칙으로는 서로 달랐던 똑같은 두 파일
    con = sqlite3.connect(ps.db_path())
    for f, (a1, b1) in old.items():
        con.execute("UPDATE fp SET ver=1, hash=?, tile=? WHERE key=?", (a1, b1, ps._key(f)))
    con.commit(); con.close()
    pm.save(pm.rows_for(pm.SKIP, [pm.key_of(*v) for v in old.values()]), [pm.key_of(*_fp(str(h[0]))[:2])])
    m0 = pm.load()[0]
    r = ps.find(d1, only=[str(h[0])] + P("c1.jpg"))
    chk(len(pm.split(r.items, r.groups[1], r.marks)[2]) == 1 and pm.load()[0] == m0, "B 옛 지문으로 정한 사진 — 고른 것만 볼 때도 적용 제외, 기록은 그대로")
    r = ps.find(d1)
    sk = [nm(r, g) for g in pm.split(r.items, r.groups[1], r.marks)[2]]
    chk(["h1.heic", "h2.heic"] in sk, "B ★ 그 뒤 폴더 전체에서도 풀리지 않는다", str(sk))
    for f in h:
        f.unlink()
    os.remove(tmp / "h.png")
    for x in (pm.db_path(), ps.db_path()):
        for s in ("", "-wal", "-shm"):
            if os.path.exists(str(x) + s):
                os.remove(str(x) + s)

    # ── 창 ──
    boxes = []
    for k in ("question", "warning"):
        setattr(QMessageBox, k, staticmethod(lambda *a, **kw: (boxes.append(a[2]), Y)[1]))
    QMessageBox.information = staticmethod(lambda *a, **k: (boxes.append(a[2]), QMessageBox.StandardButton.Ok)[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda q: os.rename(q, str(trash / Path(q).name)))
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.open_folder(tmp)
    pump(lambda: sum(1 for _ in bt._iter_file_nodes()) >= 9); pump(rest=.8)
    node = lambda n: next(it for it in bt._iter_file_nodes() if Path(str(it.data(0, bt.DATA_FILE))).name == n)

    def row(n, m=M.NoModifier):
        it = node(n); bt.tree.scrollToItem(it); app.processEvents()
        QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, m, bt.tree.visualItemRect(it).center()); app.processEvents()

    def pick(popup):
        """뜬 우클릭 메뉴에서 '비슷한 사진 찾기' 를 누른다 → 그 글."""
        got = []
        from PyQt6.QtCore import QTimer
        def press():
            m = QApplication.activePopupWidget()
            a = next((x for x in (m.actions() if m else []) if x.text().startswith("비슷한 사진 찾기")), None)
            got.append((a.text(), a.isEnabled()) if a else None)
            if a and a.isEnabled():
                QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a).center())
            elif m:
                m.close()
        QTimer.singleShot(250, press)
        popup(); pump(lambda: bool(got)); pump(rest=.2)
        w = mw.__dict__.get("_photo_similar")
        if w is not None:
            pump(lambda: w.res is not None and not w._busy); pump()
        return got[0] if got else None

    def menu(n):
        p = bt.tree.visualItemRect(node(n)).center()
        return pick(lambda: QApplication.sendEvent(bt.tree.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, bt.tree.viewport().mapToGlobal(p))))

    back = lambda: (mw.raise_(), mw.activateWindow(), pump())
    W = lambda: mw._photo_similar
    inn = lambda: sorted(Path(i.path).name for i in W().res.items if not i.gone)

    # ── C ──
    row("a1.jpg"); row("a2.jpg", M.ControlModifier); row("b1.jpg", M.ControlModifier)
    t = menu("a2.jpg")
    chk(t == ("비슷한 사진 찾기 (3장)", True), "C 여러 장이면 메뉴에 장수", str(t))
    chk(inn() == ["a1.jpg", "a2.jpg", "b1.jpg"] and len(W().todo) == 1, "C 고른 사진끼리만 찾는다", str(inn()))
    # ── D ──
    w = W()
    chk(w.lbl_folder.text() == "고른 사진 3장" and w.btn_wide.isVisible() and not w.chk_sub.isEnabled(), "D 고른 사진 3장·넓히는 단추·하위 폴더 흐림", w.lbl_folder.text())
    res = w.res; mw._photo_similar_dialog(P("b1.jpg", "a1.jpg", "a2.jpg")); pump(rest=.3)
    chk(w.res is res, "D 같은 사진으로 다시 부르면 그대로 앞으로")
    back(); row("a1.jpg"); row("b2.jpg", M.ControlModifier)
    t = menu("a1.jpg")
    chk(W() is w and inn() == ["a1.jpg", "b2.jpg"] and "고른 사진 2장 가운데 비슷한 사진이 없습니다." in w.lbl_info.text(), "D 다른 것을 골라 다시 부르면 새 목록, 없으면 분명히", "%s %s" % (inn(), w.lbl_info.text()))
    QTest.mouseClick(w.btn_wide, Qt.MouseButton.LeftButton); pump(lambda: w.res is not None and not w._busy); pump()
    chk(len(inn()) == 9 and not w.btn_wide.isVisible() and w.chk_sub.isEnabled() and w.lbl_folder.text() == str(tmp), "D [폴더 전체에서 찾기]", str((len(inn()), w.lbl_folder.text())))
    back(); row("a1.jpg"); row("b2.jpg", M.ControlModifier); t = menu("c1.jpg")
    chk(t == ("비슷한 사진 찾기", True) and len(inn()) == 9, "C 고르지 않은 사진 위에서는 폴더 전체", str((t, len(inn()))))
    w.close(); pump(); back(); row("a1.jpg"); t = menu("a1.jpg")
    chk(t == ("비슷한 사진 찾기", True) and len(inn()) == 9, "C 한 장이면 폴더 전체", str(t))

    # ── E ──
    back(); row("a1.jpg")
    for x in ("a2.jpg", "a3.jpg", "c1.jpg"):
        row(x, M.ControlModifier)
    menu("a1.jpg"); w = W()
    chk(inn() == ["a1.jpg", "a2.jpg", "a3.jpg", "c1.jpg"], "E 네 장", str(inn()))
    it = node("a2.jpg")
    a, b = Path(str(it.data(0, bt.DATA_FILE))), d1 / "새이름.jpg"
    bt._rename_bg(a, b, ""); bt._after_rename(it, a, b); pump()
    w.checked = {next(i for i, x in enumerate(w.res.items) if x.path.endswith("a3.jpg"))}; w._checks_to_rows()
    w.delete_checked(); pump(rest=.4)
    chk(not (d1 / "a3.jpg").exists() and w.lbl_folder.text() == "고른 사진 3장", "E 지운 뒤 장수가 줄어든다", w.lbl_folder.text())
    QTest.mouseClick(w.btn_again, Qt.MouseButton.LeftButton); pump(lambda: w.res is not None and not w._busy); pump()
    chk(inn() == ["a1.jpg", "c1.jpg", "새이름.jpg"], "E [다시 찾기] — 새 이름으로, 지운 것은 빼고", str(inn()))
    nd = tmp / "하나2"; os.rename(d1, nd); w._folder_moved(str(d1), str(nd)); w._again(); pump(lambda: w.res is not None and not w._busy)
    chk(inn() == ["a1.jpg", "c1.jpg", "새이름.jpg"] and all("하나2" in i.path for i in w.res.items), "E 폴더 이름이 바뀌어도", str(inn()))
    w.close()

    def put_back():
        try:
            os.rename(nd, d1)
            return True
        except PermissionError:                                    # 폴더 감시·그림 읽기가 아직 쥐고 있다
            return False
    pump(put_back, timeout=10); pump()

    # ── F ──
    back(); mw.open_folder(d1); pump(lambda: sum(1 for _ in bt._iter_file_nodes()) >= 7); pump(rest=.8)
    row("b1.jpg"); strip = mw._photo_strip; pump(lambda: len(strip.paths()) >= 7, timeout=6)
    path = lambda n: next(p for p in strip.paths() if Path(p).name == n)

    def tap(n, m=M.NoModifier):
        it = strip._items[path(n)]; strip.scrollToItem(it); app.processEvents()
        QTest.mouseClick(strip.viewport(), Qt.MouseButton.LeftButton, m, strip.visualItemRect(it).center()); pump()
    tap("b1.jpg"); tap("b2.jpg", M.ControlModifier); tap("b3.jpg", M.ControlModifier)
    vid = [p for p in strip.paths() if p.endswith(".mp4")]
    if vid:
        tap("m.mp4", M.ControlModifier)
    t = pick(lambda: strip.menuRequested.emit(path("b2.jpg"), QPoint(10, 10)))
    chk(t == ("비슷한 사진 찾기 (3장)", True) and inn() == ["b1.jpg", "b2.jpg", "b3.jpg"], "F 썸네일 줄에서 고른 사진끼리", str((t, inn())))
    chk(bool(vid) and "1개는 견주지 않았습니다" in W().lbl_info.text(), "F 섞인 동영상은 뺀 수로 알린다", str((vid, W().lbl_info.text())))

    # ── G ──
    w = W(); slow = []
    ps.fingerprint = lambda q: (slow.append(q), time.sleep(.25), _fp(q))[2]
    for s in ("", "-wal", "-shm"):
        if os.path.exists(str(ps.db_path()) + s):
            os.remove(str(ps.db_path()) + s)
    from PyQt6.QtCore import QTimer
    QTimer.singleShot(200, lambda: mw._photo_similar_dialog(P("c1.jpg", "c2.jpg")))
    w.start(str(d1)); pump(lambda: w.res is not None and not w._busy and w.only is not None); pump()
    chk(w.res is not None and inn() == ["c1.jpg", "c2.jpg"] and len(w.todo) == 1, "G 찾는 중에 다시 부르면 새것을 찾는다", str((w.only, w.res and inn())))
    ps.fingerprint = _fp
    w.close(); pump()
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
        if own.name == "polypdf_photo_simsel_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
