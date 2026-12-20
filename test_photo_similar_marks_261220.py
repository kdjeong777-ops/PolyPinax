# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 창 안 단축키와 정리함·적용 제외 (사진 보기 SOT §4.49.6·입력 장치 SOT §3.2.10, 261211-219·-221). 사진은 모두 만들어 낸다.

A. 기록 모듈 — 적용 제외·정리함 가르기, 새 사진·사본이 들어오면 미처리, 이름·폴더가 바뀌어도 남음, 손상이면 `.bad` 로 옮기고 새로, 더 새 판은 건드리지 않음
B. 키 — 실제 키 이벤트로: 모든 묶음 체크·해제·묶음 체크·남길 사진·적용 제외·앞뒤 묶음·사진·확대·다시 찾기·지우기(확인 창)
C. 콤보·체크 칸에 초점이 있으면 화살표·Space 는 그 칸의 것, 본 창의 같은 키는 움직이지 않음
D. 적용 제외 — 미처리·모든 묶음 체크·지우기에서 빠지고 개수가 맞는다, 되돌리기, 우클릭 메뉴, 체크 칸 없음
E. 정리함 — 지운 뒤 한 장만 남아도 보인다, 다시 찾아도·창을 닫았다 열어도 남는다, 새 닮은 사진이 생기면 미처리
G. HEIC 열쇠는 썸네일 캐시가 있든 없든 같다, 옛 지문(판 1)으로 정해 둔 묶음은 새 열쇠로 옮겨진다(261211-226)
F. 정리함·적용 제외 보기에서는 지울 수 없고, 돌아오면 체크가 그대로
"""
import os, shutil, sqlite3, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_simmark_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 정리함", echo=False)
import numpy as np
from PIL import Image

fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
U, K, M = Qt.ItemDataRole.UserRole, Qt.Key, Qt.KeyboardModifier
CS = M.ControlModifier | M.ShiftModifier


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


def scene(seed):
    r = np.random.RandomState(seed)
    return Image.fromarray((r.rand(6, 8, 3) * 255).astype("uint8")).resize((640, 480), Image.Resampling.BICUBIC)


def shot(p, seed, k):
    p.parent.mkdir(parents=True, exist_ok=True)
    scene(seed).resize((640 - 60 * k, 480 - 45 * k)).save(p, quality=92 - k)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simmark_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simmark_trash_"))
try:
    # ── A ──
    from viewer import photo_similar as ps, photo_similar_marks as pm

    def its(*keys):
        out = []
        for k in keys:
            it = ps.Item("x", 1, 1); it.key = k; out.append(it)
        return out

    a, b, c, d = (pm.key_of(x * 16, x * 768) for x in (b"a", b"b", b"c", b"d"))
    mk = {**pm.rows_for(pm.SKIP, [a, b]), **pm.rows_for(pm.DONE, [c])}
    chk(pm.split(its(a, b, c), [[0, 1]], mk) == ([], [[2]], [[0, 1]]), "A 적용 제외·정리함(한 장)으로 가른다")
    chk(pm.split(its(a, b, d), [[0, 1, 2]], mk)[0] == [[0, 1, 2]], "A 새로 닮은 사진이 들어오면 다시 미처리")
    chk(pm.split(its(a, b), [], mk)[2] == [[0, 1]], "A 닮은 정도를 바꿔 묶음이 풀려도 적용 제외에 보인다")
    chk(pm.split(its(c, c), [[0, 1]], mk)[0] == [[0, 1]], "A 정리한 사진의 사본이 생기면 미처리")
    chk(pm.split(its(a, c), [[0, 1]], mk)[0] == [[0, 1]], "A 따로 정한 두 묶음이 합쳐지면 미처리")
    two = pm.rows_for(pm.SKIP, [a, a])
    chk(pm.split(its(a, a), [[0, 1]], two)[2] == [[0, 1]] and pm.split(its(a, a, a), [[0, 1, 2]], two)[0], "A 똑같은 파일 묶음은 장수까지 본다")
    pm.save(mk); pm.save({}, [a])
    chk(set(pm.load()[0]) == {b, c} and pm.load()[1] == pm.OK, "A 적고 지우고 읽기")
    p = pm.db_path()
    for s in ("-wal", "-shm"):
        if os.path.exists(str(p) + s):
            os.remove(str(p) + s)
    p.write_bytes(b"broken " * 900)
    r = pm.load()
    chk(r == ({}, pm.RESET) and Path(str(p) + ".bad").exists(), "A 손상 — 옆으로 옮기고 새로", str(r))
    con = sqlite3.connect(p); con.execute("PRAGMA user_version=99"); con.commit(); con.close()
    was = p.read_bytes()
    chk(pm.load() == ({}, pm.OFF) and p.read_bytes() == was, "A 더 새 판은 건드리지 않는다")
    pm.load()
    from viewer import settings_store
    lg = settings_store.settings_dir() / settings_store.ERROR_LOG_NAME
    chk(lg.exists() and lg.read_text(encoding="utf-8").count("[photo_similar_marks] newer schema 99 > 1") == 1, "A 더 새 판이면 error.log 에 한 줄(한 번만)")
    os.remove(p)

    # ── G ── (.heic 이름의 PNG — Pillow 는 내용으로 연다. 이 PC 의 해독기는 HEIC 를 쓰지 못한다)
    from viewer.widgets.photo_strip import load_thumb
    h1 = tmp / "폰"
    h1.mkdir()
    pics = []
    for s in range(12):
        f = h1 / ("h%02d.heic" % s)
        with open(f, "wb") as fh:
            scene(40 + s).save(fh, "PNG")
        pics.append(f)
    key = lambda f: pm.key_of(*ps.fingerprint(f)[:2])
    k0 = [key(f) for f in pics]                                   # 썸네일 캐시가 없을 때
    for f in pics:
        load_thumb(str(f)); load_thumb(str(f))                    # 목록에서 본 뒤
    chk([key(f) for f in pics] == k0, "G ★ HEIC 열쇠가 썸네일 캐시가 있든 없든 같다")
    shutil.copy2(pics[0], h1 / "h00 복사본.heic")
    two = ps.find(h1)
    chk(len(two.same) == 1 and len(two.same[0]) == 2, "G ★ 하나만 목록에서 본 똑같은 HEIC 도 '똑같은 파일' 로", two.same)
    # 옛 판(1) 지문으로 정해 둔 묶음 — 두 파일이 옛 열쇠로는 서로 달랐던 경우까지
    old = {f: (bytes([9, i]) * 8, bytes([7, i]) * 384) for i, f in enumerate((pics[0], h1 / "h00 복사본.heic"))}
    j1 = h1 / "j.jpg"; shot(j1, 70, 0)
    ps.find(h1)
    con = sqlite3.connect(ps.db_path())
    for f, (a1, b1) in old.items():
        con.execute("UPDATE fp SET ver=1, hash=?, tile=? WHERE key=?", (a1, b1, ps._key(f)))
    con.execute("UPDATE fp SET ver=1 WHERE key=?", (ps._key(j1),)); con.commit(); con.close()
    ok = [pm.key_of(*v) for v in old.values()]
    jk = key(j1)
    pm.save({**pm.rows_for(pm.SKIP, ok), **pm.rows_for(pm.DONE, [jk])})
    made, _fp = [], ps.fingerprint
    ps.fingerprint = lambda q: (made.append(Path(q).name), _fp(q))[1]
    for turn in (1, 2):
        r = ps.find(h1)
        t, dn, sk = pm.split(r.items, r.groups[1], r.marks)
        chk(not t and len(sk) == 1 and sorted(Path(r.items[i].path).name for i in sk[0]) == ["h00 복사본.heic", "h00.heic"] and len(dn) == 1,
            "G ★ 옛 지문으로 정한 묶음이 풀리지 않는다 %d" % turn, (t, dn, sk))
    chk(sorted(made) == ["h00 복사본.heic", "h00.heic"], "G 다시 만드는 것은 HEIC 뿐, 한 번만", made)
    ps.fingerprint = _fp
    # 옮기기 전에 멈춰도 다음에 옮긴다
    con = sqlite3.connect(ps.db_path())
    for f, (a1, b1) in old.items():
        con.execute("UPDATE fp SET ver=1, hash=?, tile=? WHERE key=?", (a1, b1, ps._key(f)))
    con.commit(); con.close()
    pm.save({}, [key(pics[0])])
    n_go, _ho = [0], ps.hash_of
    from viewer.twoup import MergeCancelled
    def stop_say(*a):
        return not made2
    made2 = []
    ps.fingerprint = lambda q: (made2.append(q), time.sleep(.1), _fp(q))[2]
    try:
        ps.find(h1, progress=stop_say); cut = False
    except MergeCancelled:
        cut = True
    ps.fingerprint = _fp
    r = ps.find(h1)
    chk(cut and len(pm.split(r.items, r.groups[1], r.marks)[2]) == 1, "G 살피다 취소해도 다음에 옮겨진다", (cut, len(r.marks)))
    for q in (pm.db_path(), ps.db_path()):
        for s in ("", "-wal", "-shm"):
            if os.path.exists(str(q) + s):
                os.remove(str(q) + s)

    # ── 준비 ──
    d1 = tmp / "하나"
    for s, n, seed in (("a", 4, 1), ("b", 3, 2), ("c", 3, 3), ("e", 2, 5)):
        for k in range(n):
            shot(d1 / ("%s%d.jpg" % (s, k + 1)), seed, k)
    boxes, yes = [], [QMessageBox.StandardButton.Yes]
    QMessageBox.question = staticmethod(lambda *a, **k: (boxes.append(("q", a[2])), yes[0])[1])
    QMessageBox.information = staticmethod(lambda *a, **k: (boxes.append(("i", a[2])), QMessageBox.StandardButton.Ok)[1])
    QMessageBox.warning = staticmethod(lambda *a, **k: (boxes.append(("w", a[2])), QMessageBox.StandardButton.No)[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda q: os.rename(q, str(trash / ("%s_%d" % (Path(q).name, len(os.listdir(trash)))))))
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)

    def open_find(folder):
        mw.open_folder(folder)
        n = len(list(folder.rglob("*.jpg")))
        pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == n); pump(rest=.6)
        mw._photo_similar_dialog()
        w = mw._photo_similar
        pump(lambda: w.res is not None and w.folder == str(folder) and not w._busy); pump()
        w.activateWindow(); pump()
        return w

    dlg = open_find(d1)
    name = lambda i: os.path.basename(dlg.res.items[i].path)
    names = lambda gs: sorted(name(g[0])[0] for g in gs)
    ticked = lambda: sorted(name(i)[:2] for i in dlg.checked)
    cur = lambda: name(dlg._current_group()[0])[0]
    key = lambda k, m=M.NoModifier: (QTest.keyClick(app.focusWidget() or dlg, k, m), pump())
    go = lambda s: (dlg.lst_groups.setCurrentIndex(dlg.model.index(next(r for r, g in enumerate(dlg.groups) if name(g[0])[0] == s))), pump())
    count = lambda: [int(dlg.views.button(v).text().split()[-1]) for v in range(4)]
    click = lambda b: (QTest.mouseClick(b, Qt.MouseButton.LeftButton), pump())
    chk(count() == [4, 0, 0, 4] and dlg.lst_groups.hasFocus(), "준비 — 미처리 4, 묶음 목록에 초점", "%s %s" % (count(), app.focusWidget()))

    # ── B ──
    key(K.Key_A, CS); chk(len(dlg.checked) == 8, "B Ctrl+Shift+A 모든 묶음 체크", str(ticked()))
    key(K.Key_D, CS); chk(not dlg.checked, "B Ctrl+Shift+D 모두 해제")
    go("a")
    key(K.Key_G, CS); on = ticked(); key(K.Key_G, CS)
    chk(on == ["a2", "a3", "a4"] and not dlg.checked, "B Ctrl+Shift+G 묶음 체크·해제", str(on))
    key(K.Key_Space); on = ticked(); key(K.Key_Space)
    chk(on == ["a2", "a3", "a4"] and not dlg.checked, "B 묶음 목록의 Space", str(on))
    r0 = dlg.lst_photos.currentRow(); key(K.Key_Right); r1 = dlg.lst_photos.currentRow(); key(K.Key_Left)
    chk((r0, r1, dlg.lst_photos.currentRow()) == (1, 2, 1), "B ←→ 앞·뒤 사진(묶음 목록에 초점)", str((r0, r1)))
    key(K.Key_Right); key(K.Key_K, CS)
    chk(ticked() == ["a1", "a2", "a4"] and dlg.keepers(dlg._current_group()) == [i for i in dlg._current_group() if name(i) == "a3.jpg"], "B Ctrl+Shift+K 남길 사진으로", str(ticked()))
    dlg.reset_keep(dlg._current_group())
    row = dlg.lst_groups.currentIndex().row()
    key(K.Key_PageDown, M.ControlModifier); r1 = dlg.lst_groups.currentIndex().row(); key(K.Key_PageUp, M.ControlModifier)
    chk(abs(r1 - row) == 1 or row == 3, "B Ctrl+PgDn·PgUp 앞뒤 묶음", "%d %d" % (row, r1))
    go("a"); dlg.pair.setFocus(); pump()
    key(K.Key_Space); on = ticked(); key(K.Key_Space)
    chk(on == ["a2"] and not dlg.checked, "B 크게 보기의 Space = 오른쪽 사진 체크", str(on))
    key(K.Key_Down); chk(dlg.lst_photos.currentRow() == 2, "B 크게 보기의 ↓ = 아래 사진")
    key(K.Key_Plus, M.ControlModifier); z1 = dlg.pair.zoom; key(K.Key_Equal, M.ControlModifier); z2 = dlg.pair.zoom
    key(K.Key_Minus, M.ControlModifier); z3 = dlg.pair.zoom; key(K.Key_0, M.ControlModifier)
    chk(1 < z1 < z2 > z3 > 1 and dlg.pair.zoom == 1, "B Ctrl++·Ctrl+-·Ctrl+0", str((z1, z2, z3)))
    from viewer.widgets import key_hints
    kh = [key_hints.key_for(w) for w in (dlg.btn_all, dlg.btn_none, dlg.btn_del, dlg.btn_skip, dlg.btn_again)]
    chk(all(kh), "B 단추 풍선에 키", str(kh))

    # ── C ──
    dlg.cmb_level.setFocus(); pump()
    lv, g0 = dlg.cmb_level.currentIndex(), dlg.lst_photos.currentRow()
    key(K.Key_Down); key(K.Key_Up); key(K.Key_Right); key(K.Key_Left)
    chk(dlg.cmb_level.hasFocus() and dlg.cmb_level.currentIndex() == lv, "C 콤보의 화살표는 콤보의 것", str(dlg.cmb_level.currentIndex()))
    key(K.Key_A, CS); chk(len(dlg.checked) == 8, "C 콤보에 초점이 있어도 창의 키는 듣는다"); key(K.Key_D, CS)
    dlg.btn_all.setFocus(); pump(); key(K.Key_Space)
    chk(len(dlg.checked) == 8, "C 단추의 Space = 그 단추"); key(K.Key_D, CS)

    # ── D ──
    dlg.lst_groups.setFocus(); go("b"); dlg.check_group(dlg._current_group(), True); nxt = dlg.groups[min(dlg.lst_groups.currentIndex().row() + 1, 3)]
    key(K.Key_H, CS)
    chk(count() == [3, 0, 1, 4] and not dlg.checked and "b" not in names(dlg.groups), "D Ctrl+Shift+H — 미처리에서 빠지고 체크도 풀린다", str((count(), ticked())))
    chk(dlg._current_group() and (name(nxt[0])[0] == "b" or cur() == name(nxt[0])[0]), "D 바로 아래 묶음으로")
    key(K.Key_A, CS); chk(not [x for x in ticked() if x[0] == "b"] and len(dlg.checked) == 6, "D 모든 묶음 체크에서 빠진다", str(ticked()))
    n = len(dlg.checked)
    click(dlg.views.button(2))
    ix = dlg.model.index(0)
    chk(names(dlg.groups) == ["b"] and not dlg.btn_del.isEnabled() and len(dlg.checked) == n and dlg.model.data(ix, Qt.ItemDataRole.CheckStateRole) is None
        and not dlg.lst_photos.item(0).flags() & Qt.ItemFlag.ItemIsUserCheckable, "F 적용 제외 보기 — 체크 칸 없음·지우기 꺼짐, 체크는 남는다")
    boxes.clear(); key(K.Key_Delete); key(K.Key_G, CS); key(K.Key_K, CS)
    chk(not boxes and len(dlg.checked) == n and not dlg.kept, "F 그 보기에서 Del·묶음 체크·남길 사진 키는 아무 일도 안 한다", str(boxes))
    vp = dlg.lst_groups.viewport(); pos = dlg.lst_groups.visualRect(ix).center()
    QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos))); app.processEvents()
    m = QApplication.activePopupWidget()
    act = next((x for x in (m.actions() if m else []) if x.text().startswith("미처리로 되돌리기")), None)
    if act:
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(act).center())
    pump()
    chk(act is not None and count() == [4, 0, 0, 4], "D 우클릭 '미처리로 되돌리기'", str(count()))
    click(dlg.views.button(3)); go("b"); click(dlg.btn_skip)
    chk(count() == [3, 0, 1, 4] and cur() == "b" and dlg.btn_skip.text() == "미처리로 되돌리기", "D 전체 보기에서는 자리에 남고 단추가 바뀐다", str(count()))
    click(dlg.views.button(0))

    # ── E ──
    key(K.Key_D, CS); dlg.lst_groups.setFocus(); go("a"); key(K.Key_G, CS)
    yes[0] = QMessageBox.StandardButton.No; boxes.clear(); key(K.Key_Delete)
    chk([x[0] for x in boxes] == ["q"] and (d1 / "a2.jpg").exists(), "B Del — 확인 창을 거친다", str(boxes))
    yes[0] = QMessageBox.StandardButton.Yes; key(K.Key_Delete); pump()
    chk(count() == [2, 1, 1, 4] and sorted(x.name for x in d1.glob("a*")) == ["a1.jpg"], "E 정리한 묶음은 정리함으로", str(count()))
    go("c"); g = dlg._current_group(); dlg.set_keep(g, g[:2]); key(K.Key_Delete); pump()
    chk(count() == [1, 2, 1, 4], "E 사람이 두 장을 남긴 묶음도 정리함", str(count()))
    click(dlg.views.button(1))
    chk(sorted(len(x) for x in dlg.groups) == [1, 2], "E 정리함 — 한 장만 남은 묶음도 보인다")
    go("a"); chk(dlg.lst_photos.count() == 1 and dlg.pair._p[0].endswith("a1.jpg") and not dlg.pair._p[1], "E 한 장 묶음의 크게 보기")
    key(K.Key_Right); key(K.Key_Left)
    click(dlg.views.button(0))
    key(K.Key_R, M.ControlModifier); pump(lambda: not dlg._busy and dlg.res is not None)
    chk(count() == [1, 2, 1, 4], "E Ctrl+R 다시 찾기 뒤에도 남는다", str(count()))
    dlg.close(); pump()
    os.rename(d1 / "b1.jpg", d1 / "바뀐 이름.jpg")
    d2 = tmp / "옮긴 폴더"; os.rename(d1, d2)
    dlg = open_find(d2)
    chk(count() == [1, 2, 1, 4], "E 닫았다 열어도, 이름·폴더가 바뀌어도 남는다", str(count()))
    dlg.close(); pump()
    shot(d2 / "a9.jpg", 1, 3)
    shutil.copy(d2 / "e1.jpg", d2 / "e9.jpg")
    dlg = open_find(d2)
    chk(count() == [2, 1, 1, 4] and names(dlg.todo) == ["a", "e"], "E 정리한 사진과 닮은 새 사진이 생기면 다시 미처리", str((count(), names(dlg.todo))))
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
        if own.name == "polypdf_photo_simmark_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
