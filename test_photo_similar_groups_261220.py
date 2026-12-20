# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — [이 묶음 체크] 단추, 묶음 목록의 썸네일 보기, 여러 묶음·묶음째 지우기 (사진 보기 SOT §4.49, 261211-239·-240). 사진은 모두 만들어 낸다.

A. [이 묶음 체크] 단추 — 실제 클릭·Ctrl+Shift+G 가 같은 일, 남길 사진은 체크하지 않음, 모두 체크돼 있으면 해제(글도 바뀜), 정한 묶음에서는 흐리게
B. 보기 전환 — 썸네일·목록 실제 클릭, 지금 묶음·체크·보기 나누기 그대로, 고른 보기는 설정에 남고 다음 창에 이어짐, 칸 폭은 목록 폭에 맞음
C. 썸네일 칸 — 남길 사진 그림·장수·비울 용량·체크 칸(실제 클릭)·화살표, 보이는 칸의 그림만 읽는다
D. 여러 묶음 — Ctrl·Shift 클릭 뒤 체크·해제·적용 제외, 크게 보기는 지금 묶음
E. 묶음째 지우기 — 확인 창 하나(묶음 수·장수·'남길 사진까지'·기본 [아니요]), [아니요] 면 그대로, 남길 사진까지 휴지통, 다른 묶음·체크는 그대로,
   그 사이 바뀐 사진은 지우지 않음, 우클릭 메뉴, 정한 묶음은 지우지 않음
F. 묶음 5천 개 — 전환·끝까지 스크롤의 최장 정지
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
QCoreApplication.setApplicationName("polypdf_photo_simgrp_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 묶음 목록", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="polypdf_simgrp_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_simgrp_trash_"))
try:
    for s, n, seed in (("a", 4, 1), ("b", 3, 2), ("c", 3, 3), ("d", 3, 4), ("e", 2, 5), ("f", 2, 6)):
        for k in range(n):
            shot(tmp / ("%s%d.jpg" % (s, k + 1)), seed, k)
    boxes, yes = [], [N]
    ask = lambda kind: staticmethod(lambda *a, **k: (boxes.append((kind, a[2], a[4] if len(a) > 4 else None)), yes[0])[1])
    QMessageBox.question, QMessageBox.warning = ask("q"), ask("w")
    QMessageBox.information = staticmethod(lambda *a, **k: (boxes.append(("i", a[2], None)), QMessageBox.StandardButton.Ok)[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda q: os.rename(q, str(trash / Path(q).name)))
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
    pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 17); pump(rest=.6)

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

    # ── A ──
    b = dlg.btn_group
    cell("a")
    chk(b.isVisible() and b.isEnabled() and b.text() == "이 묶음 체크" and len(dlg.groups) == 6, "A 단추가 있고 켜져 있다", b.text())
    click(b)
    chk(ticked() == ["a2", "a3", "a4"] and b.text() == "이 묶음 체크 해제", "A 단추 — 남길 사진만 빼고 체크, 글은 해제로", "%s %s" % (ticked(), b.text()))
    click(b)
    chk(not dlg.checked and b.text() == "이 묶음 체크", "A 다시 누르면 해제")
    key(K.Key_G, CS); on = ticked(); key(K.Key_G, CS)
    chk(on == ["a2", "a3", "a4"] and not dlg.checked, "A Ctrl+Shift+G 가 단추와 같은 일", str(on))
    from viewer.widgets import key_hints
    chk(key_hints.key_for(b), "A 단추 풍선에 키")
    g = dlg._current_group(); dlg.set_keep(g, [g[2]]); dlg._check([g], False); click(b)
    chk(len(dlg.checked) == 3 and g[2] not in dlg.checked, "A 사람이 바꾼 남길 사진도 체크하지 않는다", str(ticked()))
    dlg.reset_keep(g)
    cell("f"); click(dlg.btn_skip); click(dlg.views.button(2))
    chk(not b.isEnabled() and not dlg.btn_whole.isEnabled(), "A 적용 제외 보기 — 단추가 흐리다")
    click(b); key(K.Key_G, CS); click(dlg.btn_whole)
    chk(not dlg.checked and not boxes, "A 그 보기에서는 키도 아무 일 안 한다", str(boxes))
    click(dlg.views.button(0))

    # ── B ──
    cell("c"); click(b); r0 = lg.currentIndex().row(); t0 = ticked()
    click(dlg.looks.button(1))
    chk(dlg.grid and lg.currentIndex().row() == r0 and ticked() == t0 and dlg.views.checkedId() == 0, "B 썸네일로 — 지금 묶음·체크·보기 나누기 그대로", str((lg.currentIndex().row(), ticked(), dlg.view)))
    chk(mw._photo_prefs().get("similar_view") == "thumb", "B 고른 보기가 설정에 남는다")
    rs = [lg.visualRect(dlg.model.index(r)) for r in range(len(dlg.groups))]
    cols = sum(1 for r in rs if r.top() == rs[0].top()); w = lg.viewport().width()
    chk(cols >= 2 and w - rs[0].width() * cols < rs[0].width() // 2, "B 한 줄에 여러 칸, 남는 폭이 없다", "%d칸 %s / %d" % (cols, rs[0], w))
    dlg.split.setSizes([160, 400, 560]); pump(rest=.3)
    rs = [lg.visualRect(dlg.model.index(r)) for r in range(len(dlg.groups))]
    chk(rs[0].left() == rs[1].left() and rs[1].top() > rs[0].top() and rs[0].right() <= lg.viewport().width(), "B 좁히면 한 칸씩", str(rs[:2]))
    dlg.split.setSizes([420, 330, 400]); pump(rest=.3)
    n_rect = len({(r.left(), r.top()) for r in (lg.visualRect(dlg.model.index(k)) for k in range(len(dlg.groups)))})
    chk(n_rect == len(dlg.groups), "B 칸이 겹치지 않는다")

    # ── C ──
    pump(lambda: all(dlg.keepers(g)[0] in dlg._thumbs for g in dlg.groups))
    chk(all(dlg.keepers(g)[0] in dlg._thumbs for g in dlg.groups), "C 남길 사진의 썸네일이 배경에서 온다")
    img = lg.viewport().grab().toImage(); r = at("a")
    img = lg.viewport().grab().toImage()
    seen = {img.pixel(x, y) for x in range(r.left() + 30, r.right() - 10, 5) for y in range(r.top() + 25, r.top() + r.height() // 2, 5)}
    chk(len(seen) > 40, "C 칸에 사진이 그려진다", str(len(seen)))
    free = sum(dlg.res.items[i].size for i in dlg.groups[ix("a").row()][1:])
    from viewer.doc_info import fmt_bytes
    chk(fmt_bytes(free) in dlg.model.cell_text(dlg.groups[ix("a").row()])[0] and "4" in dlg.model.cell_text(dlg.groups[ix("a").row()])[0], "C 장수·비울 용량", str(dlg.model.cell_text(dlg.groups[ix("a").row()])))
    cell("b"); r = at("a")
    QTest.mouseClick(lg.viewport(), Qt.MouseButton.LeftButton, pos=r.topLeft() + QPoint(13, 13)); pump()
    chk([x for x in ticked() if x[0] == "a"] == ["a2", "a3", "a4"] and CK(ix("a").data(Qt.ItemDataRole.CheckStateRole)) == CK.Checked, "C 칸의 체크 칸 — 실제 클릭", str(ticked()))
    QTest.mouseClick(lg.viewport(), Qt.MouseButton.LeftButton, pos=at("a").topLeft() + QPoint(13, 13)); pump()
    chk(not [x for x in ticked() if x[0] == "a"], "C 다시 누르면 해제")
    lg.setCurrentIndex(dlg.model.index(0)); lg.setFocus(); pump()
    key(K.Key_Right); c1 = lg.currentIndex().row(); key(K.Key_Down); c2 = lg.currentIndex().row(); key(K.Key_Left); c3 = lg.currentIndex().row()
    chk(c1 == 1 and c2 > c1 and c3 == c2 - 1, "C 화살표로 옆·아래 묶음", str((c1, c2, c3)))
    key(K.Key_D, CS)

    # ── D ──
    cell("a"); cell("c", M.ControlModifier)
    chk(chosen() == ["a", "c"] and cur() == "c" and dlg.pair._p[0].endswith("c1.jpg") and b.text() == "고른 묶음 체크", "D Ctrl 로 두 묶음 — 크게 보기는 지금 묶음", str((chosen(), cur(), b.text())))
    click(b)
    chk(ticked() == ["a2", "a3", "a4", "c2", "c3"] and b.text() == "고른 묶음 체크 해제" and chosen() == ["a", "c"], "D 고른 묶음들을 한 번에 체크", str(ticked()))
    key(K.Key_G, CS); chk(not dlg.checked, "D 키로 한 번에 해제")
    click(dlg.looks.button(0)); chk(chosen() == ["a", "c"], "D 보기를 바꿔도 고른 묶음은 그대로", str(chosen()))
    order = [name(g[0])[0] for g in dlg.groups]
    cell(order[0]); cell(order[2], M.ShiftModifier); chk(chosen() == sorted(order[:3]), "D Shift 로 이어 고르기", str(chosen()))
    click(dlg.btn_skip); chk(len(dlg.groups) == 2, "D 고른 묶음을 한꺼번에 적용 제외", str(len(dlg.groups)))
    click(dlg.views.button(2)); lg.setFocus(); key(K.Key_A, M.ControlModifier); click(dlg.btn_skip); click(dlg.views.button(0))
    chk(sorted(name(g[0])[0] for g in dlg.groups) == list("abcdef"), "D 되돌리기", str([name(g[0]) for g in dlg.groups]))

    # ── E ──
    click(dlg.looks.button(1))
    cell("e"); click(b); had = ticked()                                   # 다른 묶음의 체크
    cell("a"); cell("b", M.ControlModifier)
    boxes.clear(); click(dlg.btn_whole)
    chk(len(boxes) == 1 and boxes[0][0] == "w" and boxes[0][2] == N and "2묶음" in boxes[0][1] and "남길 사진까지" in boxes[0][1] and "7장" in boxes[0][1],
        "E 확인 창 하나 — 묶음 수·장수·남길 사진까지, 기본 [아니요]", str(boxes))
    chk(left() == left("a") + left("b") + left("c") + left("d") + left("e") + left("f") and len(left()) == 17 and ticked() == had and chosen() == ["a", "b"], "E [아니요] — 그대로", str((len(left()), ticked())))
    yes[0] = Y; boxes.clear(); click(dlg.btn_whole)
    chk(not left("a") and not left("b") and len(left()) == 10 and len(list(trash.iterdir())) == 7, "E 남길 사진까지 휴지통으로", str(left()))
    chk([x[0] for x in boxes] == ["w", "i"] and "2묶음" in boxes[-1][1] and ticked() == had, "E 결과 창 하나, 다른 묶음의 체크는 그대로", str((boxes, ticked())))
    chk(sorted(name(g[0])[0] for g in dlg.groups) == list("cdef") and dlg.views.button(1).text().endswith(" 0"), "E 목록에서 빠지고 정리함에 남지 않는다")
    cell("c"); boxes.clear()
    os.utime(tmp / "c1.jpg", (time.time() + 50,) * 2); click(dlg.btn_whole)
    chk(left("c") == ["c1"] and boxes[0][0] == "i", "E 그 사이 바뀐 사진은 지우지 않고 알린다", str((left("c"), boxes[:1])))
    r = at("d"); p = r.center()
    QApplication.sendEvent(lg.viewport(), QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, lg.viewport().mapToGlobal(p))); app.processEvents()
    m = QApplication.activePopupWidget()
    a = next((x for x in (m.actions() if m else []) if x.text().startswith("묶음째 지우기")), None)
    if a:
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a).center())
    pump()
    chk(a is not None and not left("d") and len(left("e")) == 2, "E 우클릭 메뉴 '묶음째 지우기'", str(left()))
    cell("f"); click(dlg.btn_skip); click(dlg.views.button(3)); lg.setFocus(); key(K.Key_A, M.ControlModifier); click(dlg.btn_whole)
    chk(len(left("f")) == 2 and not left("e"), "E 전체 보기에서 모두 골라도 적용 제외 묶음은 지우지 않는다", str(left()))
    dlg.close(); pump()

    # ── B 이어서 ──
    for s, seed in (("g", 21), ("h", 22)):
        for k in range(2):
            shot(tmp / ("%s%d.jpg" % (s, k + 1)), seed, k)
    dlg = open_find(); lg = dlg.lst_groups
    chk(dlg.grid and dlg.looks.button(1).isChecked(), "B 다시 열면 고른 보기 그대로")

    # ── F ── (가짜 묶음 5천 — 그림은 있는 사진을 돌려 쓴다)
    from viewer import photo_similar as ps
    real = [str(x) for x in tmp.glob("*.jpg")]
    items = []
    for n in range(10000):
        it = ps.Item(real[n % len(real)] if n < 60 else str(tmp / ("없음%05d.jpg" % n)), 1000 + n, 1)
        it.w, it.h, it.key = 640, 480, b"%016d" % n
        items.append(it)
    gs = [[2 * n, 2 * n + 1] for n in range(5000)]
    dlg.res.items, dlg.res.groups, dlg.res.same = items, {k: gs for k in dlg.res.groups}, []
    dlg.checked.clear(); dlg.kept.clear(); dlg._thumbs.clear(); dlg._shown = None
    from viewer.widgets.photo_similar_dialog import _key_map
    dlg._keys = _key_map(items)
    dlg._regroup(); pump(rest=.5)
    chk(len(dlg.groups) == 5000, "F 묶음 5천", str(len(dlg.groups)))

    def worst(fn, secs=1.0):
        top = [0.0]
        def spin(t):
            while time.monotonic() - t < secs:
                a = time.monotonic(); app.processEvents(); top[0] = max(top[0], time.monotonic() - a); time.sleep(.002)
        a = time.monotonic(); fn(); top[0] = time.monotonic() - a; spin(time.monotonic())
        return top[0]

    read.clear()
    res = {"목록": worst(lambda: dlg.set_look("list")), "썸네일": worst(lambda: dlg.set_look("thumb"))}
    bar = lg.verticalScrollBar()
    res["끝까지"] = worst(lambda: bar.setValue(bar.maximum()))
    def drag():
        for n in range(0, 101):
            bar.setValue(bar.maximum() * n // 100); app.processEvents()
    t = time.monotonic(); drag(); res["끌기 한 걸음"] = (time.monotonic() - t) / 101; worst(lambda: None, .4)
    res["폭 바꾸기"] = worst(lambda: dlg.split.setSizes([500, 300, 350]))
    lg.selectAll(); res["모두 고르기"] = worst(lambda: lg.selectAll())
    if os.environ.get("PROF"):
        import cProfile, pstats
        pr = cProfile.Profile(); pr.enable(); dlg.toggle_group(); pump(); dlg.toggle_group(); pr.disable()
        pstats.Stats(pr).sort_stats("cumtime").print_stats(25)
    res["모두 체크"] = worst(lambda: QTest.mouseClick(dlg.btn_group, Qt.MouseButton.LeftButton))
    print("  실측(초):", {k: round(v, 3) for k, v in res.items()}, "읽은 그림 %d" % len(read), flush=True)
    chk(max(res.values()) < 1.0 and res["끌기 한 걸음"] < .1, "F 최장 정지 1초 미만", str(res))
    chk(len(read) < 600, "F 보이는 칸의 그림만 읽는다", str(len(read)))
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
        if own.name == "polypdf_photo_simgrp_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
