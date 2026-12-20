# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 단추·키·메뉴가 다루는 묶음은 화면에 강조된 묶음과 같다 (사진 보기 SOT §4.49, 261211-245). 사진은 모두 만들어 낸다.

강조가 a 하나인데 '지금 줄' 은 b 인 때(b 를 Ctrl+클릭으로 넣었다 뺌)에 b 가 남길 사진까지 지워졌다.
A. 그 차례를 실제 Ctrl+클릭으로 — 목록·썸네일 보기, 크게 보기·사진 줄도 a, 휴지통에 넘긴 경로 = 강조된 묶음
B. 체크(단추·Ctrl+Shift+G·Space)·남길 사진으로(K)·적용 제외·체크한 사진 지우기도 같은 묶음
C. 키보드 — Ctrl+방향키는 지금 줄만 움직인다, Ctrl+PgDn 은 강조를 하나로
D. 강조가 하나도 없을 때(모두 뺌·빈 곳 누름) — 단추가 흐리고 키도 아무 일 안 한다, 크게 보기도 빈다
E. Shift 로 이어 고르고 가운데를 뺀 것, 강조 밖 칸의 Ctrl+우클릭 메뉴
F. 확인 창에 지울 묶음의 사진 이름
"""
import os, shutil, sys, tempfile, time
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
QCoreApplication.setApplicationName("polypdf_photo_simhi_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 강조된 묶음", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simhi_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simhi_trash_"))
try:
    for n, s in enumerate("abcdefghijklmnop"):
        for k in range(2):
            shot(tmp / ("%s%d.jpg" % (s, k + 1)), n + 1, k)
    boxes, yes = [], [N]
    ask = lambda kind: staticmethod(lambda *a, **k: (boxes.append((kind, a[2], a[4] if len(a) > 4 else None)), yes[0])[1])
    QMessageBox.question, QMessageBox.warning = ask("q"), ask("w")
    QMessageBox.information = staticmethod(lambda *a, **k: (boxes.append(("i", a[2], None)), QMessageBox.StandardButton.Ok)[1])
    import viewer.widgets.bookmark_tree as _btm
    sent = []                                                             # 휴지통에 넘긴 경로
    _btm._trash_fn = lambda: (lambda q: (sent.append(Path(q).name), os.rename(q, str(trash / Path(q).name))))
    from viewer.widgets import photo_strip
    read, _load = [], photo_strip.load_thumb
    photo_strip.load_thumb = lambda p, *a, **k: (read.append(p), _load(p, *a, **k))[1]
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.open_folder(tmp)
    pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 32); pump(rest=.6)

    def open_find():
        mw._photo_similar_dialog()
        w = mw._photo_similar
        pump(lambda: w.res is not None and not w._busy); pump(rest=.4)
        w.activateWindow(); pump()
        return w

    dlg = open_find()
    lg = dlg.lst_groups
    name = lambda i: os.path.basename(dlg.res.items[i].path)
    ticked = lambda: sorted(name(i)[:2] for i in dlg.checked)
    cur = lambda: name(dlg._current_group()[0])[0]
    ix = lambda s: dlg.model.index(next(r for r, g in enumerate(dlg.groups) if name(g[0])[0] == s))
    left = lambda s="": sorted(x.name[:2] for x in tmp.glob(s + "*.jpg"))
    key = lambda k, m=M.NoModifier: (QTest.keyClick(app.focusWidget() or dlg, k, m), pump())
    click = lambda b: (QTest.mouseClick(b, Qt.MouseButton.LeftButton), pump())

    def at(s):
        lg.scrollTo(ix(s)); app.processEvents()
        return lg.visualRect(ix(s))

    def cell(s, m=M.NoModifier):
        QTest.mouseClick(lg.viewport(), Qt.MouseButton.LeftButton, m, at(s).center()); pump()

    chosen = lambda: sorted(name(g[0])[0] for g in dlg._selected_groups())

    C, S = M.ControlModifier, M.ShiftModifier
    b = dlg.btn_group
    shown = lambda: "".join(sorted({name(w.data(Qt.ItemDataRole.UserRole))[0] for w in (dlg.lst_photos.item(r) for r in range(dlg.lst_photos.count()))}))
    big = lambda: "".join(sorted({os.path.basename(p)[0] for p in dlg.pair._p if p}))
    of = lambda *ss: sorted("%s%d.jpg" % (s, k) for s in ss for k in (1, 2))
    now = lambda: lg.currentIndex().row()
    chk(len(dlg.groups) == 16 and all(len(g) == 2 for g in dlg.groups), "묶음 16개", str(len(dlg.groups)))

    def toggled(x, y):
        """x 누름 → y 를 Ctrl+클릭으로 넣었다 뺀다 — 강조는 x, 지금 줄은 y."""
        cell(x); cell(y, C); cell(y, C)
        return chosen() == [x] and now() == ix(y).row()

    def whole(do=None):
        boxes.clear(); sent.clear(); yes[0] = Y
        do() if do else click(dlg.btn_whole)
        yes[0] = N
        return sorted(sent)

    # ── A·F ──
    for look, x, y in ((0, "a", "b"), (1, "c", "d")):
        nm = "썸네일" if look else "목록"
        click(dlg.looks.button(look))
        chk(toggled(x, y), "A %s — 강조는 %s 하나, 지금 줄은 %s" % (nm, x, y), str(chosen()))
        chk(shown() == x and big() == x, "A %s — 사진 줄·크게 보기도 강조된 묶음" % nm, "%s %s" % (shown(), big()))
        got = whole()
        chk(got == of(x) and len(left(y)) == 2, "A %s — 휴지통에 넘긴 것 = 강조된 묶음" % nm, str(got))
        chk(boxes and boxes[0][0] == "w" and x + "1.jpg" in boxes[0][1], "F %s — 확인 창에 지울 묶음의 사진 이름" % nm, str(boxes[:1]))
    click(dlg.looks.button(0))

    # ── B ──
    for nm, do in (("단추", lambda: click(b)), ("Ctrl+Shift+G", lambda: key(K.Key_G, CS)), ("Space", lambda: (lg.setFocus(), key(K.Key_Space)))):
        toggled("e", "f"); do()
        chk(ticked() == ["e2"], "B %s — 강조된 묶음을 체크" % nm, str(ticked()))
        do(); chk(not dlg.checked, "B %s — 다시 하면 해제" % nm, str(ticked()))
    toggled("e", "f"); click(b)
    got = whole(lambda: click(dlg.btn_del)); chk(got == ["e2.jpg"], "B 체크한 사진 지우기 — 강조된 묶음의 것만", str(got))
    toggled("g", "h"); dlg.keep_key(); chk(ticked() == ["g1"], "B 남길 사진으로 — 보이는 묶음에", str(ticked())); key(K.Key_D, CS)
    dlg.reset_keep(dlg.groups[ix("g").row()])
    toggled("g", "h"); click(dlg.btn_skip)
    chk({name(g[0])[0] for g in dlg.skips} == {"g"}, "B 적용 제외 — 강조된 묶음", str([name(g[0]) for g in dlg.skips]))

    # ── C ──
    cell("h"); lg.setFocus(); r0 = now(); key(K.Key_Down, C)
    chk(now() == r0 + 1 and chosen() == ["h"] and shown() == "h" and big() == "h", "C Ctrl+↓ — 지금 줄만 움직이고 강조·크게 보기는 그대로", str((r0, now(), chosen(), shown())))
    got = whole(); chk(got == of("h"), "C Ctrl+↓ 뒤 — 강조된 묶음만 지운다", str(got))
    order = [name(g[0])[0] for g in dlg.groups]
    cell(order[0]); cell(order[1], C); key(K.Key_PageDown, C); one = chosen()
    chk(one == [order[2]] and shown() == one[0] == big(), "C Ctrl+PgDn — 옮겨 간 묶음 하나만 강조", str((one, shown())))
    key(K.Key_PageUp, C); chk(len(chosen()) == 1 and shown() == chosen()[0], "C Ctrl+PgUp", str((chosen(), shown())))

    # ── D ──
    def none(nm):
        n = len(left())
        chk(not chosen() and not dlg.btn_whole.isEnabled() and not b.isEnabled() and not dlg.btn_skip.isEnabled(), "D %s — 강조가 없으면 단추가 흐리다" % nm, str(chosen()))
        chk(not shown() and not big(), "D %s — 사진 줄·크게 보기도 빈다" % nm, "%s %s" % (shown(), big()))
        lg.setFocus(); key(K.Key_G, CS); key(K.Key_Space); dlg.toggle_skip(); dlg.keep_key()
        got = whole(lambda: (click(dlg.btn_whole), dlg.delete_groups()))
        chk(not dlg.checked and not got and not boxes and len(left()) == n and len(dlg.skips) == 1, "D %s — 키·지우기가 아무 일도 하지 않는다" % nm, str((ticked(), got, boxes)))
    for look in (0, 1):
        click(dlg.looks.button(look))
        cell("i"); cell("i", C); none("%s 모두 뺌" % look)
        cell("i")
        chk(chosen() == ["i"] and shown() == "i" and dlg.btn_whole.isEnabled(), "D 다시 고르면 켜진다")
    click(dlg.looks.button(0)); lg.resize(lg.width(), lg.height()); p = QPoint(20, lg.viewport().height() - 4)
    if not lg.indexAt(p).isValid():
        QTest.mouseClick(lg.viewport(), Qt.MouseButton.LeftButton, pos=p); pump(); none("빈 곳 누름")
    else:
        chk(False, "D 빈 곳이 있다")
    key(K.Key_PageDown, C); chk(len(chosen()) == 1, "D 강조가 없을 때 Ctrl+PgDn 은 옆 묶음을 강조", str(chosen()))

    # ── E ──
    order = [name(g[0])[0] for g in dlg.groups]
    cell(order[0]); cell(order[2], S); cell(order[1], C); want = sorted((order[0], order[2]))
    chk(chosen() == want and shown() in want and shown() == big(), "E 이어 고르고 가운데를 뺌 — 보이는 것은 강조된 묶음", str((chosen(), shown())))
    got = whole(); chk(got == of(*want), "E 강조된 두 묶음만 지운다", str(got))
    chk("2묶음" in boxes[0][1] and any(x + "1.jpg" in boxes[0][1] for x in want), "F 여럿이면 묶음 수와 첫 이름", str(boxes[:1]))
    order = [name(g[0])[0] for g in dlg.groups]; x, y = order[0], order[2]
    cell(x); p = at(y).center()
    QTest.mousePress(lg.viewport(), Qt.MouseButton.RightButton, C, p)
    QApplication.sendEvent(lg.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, lg.viewport().mapToGlobal(p), C)); app.processEvents()
    QTest.mouseRelease(lg.viewport(), Qt.MouseButton.RightButton, C, p)
    m = QApplication.activePopupWidget(); hi = chosen()
    a = next((q for q in (m.actions() if m else []) if q.text().startswith("묶음째 지우기")), None)
    got = whole(lambda: (QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a).center()), pump())) if a else None
    chk(hi == [y] and got == of(y), "E 강조 밖 칸의 Ctrl+우클릭 — 그 칸을 강조하고 그것만", str((hi, got)))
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
        if own.name == "polypdf_photo_simhi_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
