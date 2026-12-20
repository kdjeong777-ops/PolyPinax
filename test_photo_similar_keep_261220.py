# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 남길 사진 바꾸기·묶음 체크·휠 (사진 보기 SOT §4.49, 261211-217). 사진은 모두 만들어 낸다.

A. 처음 열면 아무것도 체크되지 않고, 남길 사진 제안이 표시된다
B. 실제 우클릭 → '남길 사진으로' = 교체 + 나머지 저절로 체크, 다른 묶음은 그대로 · '더하기'·'빼기'(마지막 한 장은 못 뺌)·'제안으로 되돌리기'
   여러 줄을 골라 한꺼번에 · 남길 사진의 칸을 켜면 남길 사진이 아니게 된다 · 크게 보기 그림 위 우클릭
C. 묶음 줄의 체크 칸(실제 마우스) — 남길 사진을 뺀 모두, 끄면 해제, 일부면 반 체크, 반 체크에서 누르면 모두
D. 크게 보기 휠 — 한 칸 한 장, 끝에서 앞·뒤 묶음, Ctrl+휠은 마우스 자리 확대, 확대·자리는 사진을 넘겨도 그대로,
   터치패드 작은 값 한 손짓 = 한 장, 관성·확대 뒤 남은 휠은 넘기지 않고 곧 풀린다
E. 여러 묶음을 한 번에 지우기 — 확인 창에 묶음 수와 장수, 남길 사진은 남는다
수정 전 코드(261211-212 판)로는 B 부터 실패한다.
"""
import os, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QPoint, QPointF, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QContextMenuEvent, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QStyle, QStyleOptionViewItem

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_keep_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 남기기", echo=False)
import numpy as np
from PIL import Image

fails = []
U = Qt.ItemDataRole.UserRole
CK = Qt.CheckState


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.15:
            return True
        time.sleep(0.005)
    return False


def scene(seed):
    r = np.random.RandomState(seed)
    a = (r.rand(6, 8, 3) * 255).astype("uint8")
    return Image.fromarray(a).resize((800, 600), Image.Resampling.BICUBIC)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_keep_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_keep_trash_"))
mw = None
try:
    for s, n in (("가", 4), ("나", 3), ("다", 2)):
        im = scene(ord(s))
        for k in range(n):                                          # 1 번이 가장 커서 제안
            im.resize((800 - 80 * k, 600 - 60 * k)).save(tmp / ("%s%d.jpg" % (s, k + 1)), quality=92 - k)
    asked = []
    QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: (asked.append("경고 " + a[2]), QMessageBox.StandardButton.No)[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda p: os.rename(p, str(trash / Path(p).name)))
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.open_folder(tmp)
    pump(lambda: sum(1 for _ in mw.bookmark_tree._iter_file_nodes()) == 9)
    mw._photo_similar_dialog()
    dlg = mw._photo_similar
    pump(lambda: dlg.res is not None)
    chk(len(dlg.groups) == 3, "준비 — 세 묶음", str(len(dlg.groups)))
    name = lambda i: os.path.basename(dlg.res.items[i].path)
    row = lambda n: next(r for r in range(dlg.lst_photos.count()) if name(dlg.lst_photos.item(r).data(U)) == n)
    grow = lambda s: next(k for k, g in enumerate(dlg.groups) if name(g[0]).startswith(s))
    ticked = lambda: sorted(name(i) for i in dlg.checked)
    first = lambda n: dlg.lst_photos.item(row(n)).text().split("\n")[0]
    cur = lambda: name(dlg.lst_photos.currentItem().data(U))

    def go(s):
        dlg.lst_groups.setCurrentIndex(dlg.model.index(grow(s))); pump()

    def menu_at(w, pos):
        """실제 우클릭 — 누름·뗌과 메뉴 이벤트 → 뜬 메뉴."""
        QTest.mouseClick(w, Qt.MouseButton.RightButton, pos=pos)
        QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, w.mapToGlobal(pos)))
        app.processEvents()
        return QApplication.activePopupWidget()

    def pick(m, text):
        a = next((x for x in (m.actions() if m else []) if x.text().split("\t")[0] == text), None)
        ok = a is not None and a.isEnabled()
        if ok:
            QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a).center())
        elif m:
            m.close()
        pump()
        return ok

    vp = dlg.lst_photos.viewport()

    def right(n, text):
        it = dlg.lst_photos.item(row(n)); dlg.lst_photos.scrollToItem(it); app.processEvents()
        return pick(menu_at(vp, dlg.lst_photos.visualItemRect(it).center()), text)

    # ── A ──
    go("가")
    chk(not dlg.checked and first("가1.jpg") == "남길 사진 제안", "A 처음엔 체크 없음·제안 표시", first("가1.jpg"))
    # ── B ──
    chk(right("가3.jpg", "남길 사진으로"), "B 우클릭 '남길 사진으로'")
    chk(ticked() == ["가1.jpg", "가2.jpg", "가4.jpg"], "B 교체 — 나머지가 저절로 체크, 다른 묶음은 그대로", str(ticked()))
    chk(first("가3.jpg") == "남길 사진" and "남길" not in first("가1.jpg") and dlg.lst_photos.item(row("가3.jpg")).font().bold(), "B 남길 사진 표시가 옮겨 감")
    chk(dlg.lst_photos.item(row("가1.jpg")).checkState() == CK.Checked, "B 줄의 칸도 켜짐")
    chk(name(dlg.keepers(dlg._current_group())[0]) == "가3.jpg" and dlg.pair._p[0].endswith("가3.jpg") and dlg.pair._mark[0], "B 크게 보기 왼쪽 = 새 남길 사진")
    chk(right("가2.jpg", "남길 사진에 더하기") and ticked() == ["가1.jpg", "가4.jpg"], "B 더하기 — 두 장을 남긴다", str(ticked()))
    chk(right("가3.jpg", "남길 사진에서 빼기") and ticked() == ["가1.jpg", "가3.jpg", "가4.jpg"], "B 빼기 — 뺀 사진은 체크", str(ticked()))
    chk(not right("가2.jpg", "남길 사진에서 빼기") and "가2.jpg" not in ticked(), "B 마지막 한 장은 뺄 수 없다")
    chk(right("가2.jpg", "제안으로 되돌리기") and not dlg.checked and first("가1.jpg") == "남길 사진 제안", "B 제안으로 되돌리기 — 체크도 풀림")
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=dlg.lst_photos.visualItemRect(dlg.lst_photos.item(row("가1.jpg"))).center())
    it = dlg.lst_photos.item(row("가4.jpg")); dlg.lst_photos.scrollToItem(it)
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, dlg.lst_photos.visualItemRect(it).center())
    chk(right("가4.jpg", "남길 사진으로") and ticked() == ["가2.jpg", "가3.jpg"], "B 여러 줄을 골라 한꺼번에", str(ticked()))
    dlg.lst_photos.setCurrentRow(row("가4.jpg")); dlg.lst_photos.setFocus(); QTest.keyClick(dlg.lst_photos, Qt.Key.Key_Space); pump()
    chk("가4.jpg" in ticked() and "남길" not in first("가4.jpg") and first("가1.jpg") == "남길 사진", "B 남길 사진을 체크하면 남길 사진이 아니다", "%s %s %s" % (ticked(), first("가4.jpg"), first("가1.jpg")))
    v = dlg.pair
    dlg.lst_photos.setCurrentRow(row("가2.jpg")); pump(lambda: not v.missing())
    chk(pick(menu_at(v, QPoint(int(v.width() * .75), v.height() // 3)), "남길 사진으로") and ticked() == ["가1.jpg", "가3.jpg", "가4.jpg"], "B 크게 보는 오른쪽 그림 위 우클릭", str(ticked()))
    dlg.cmb_level.setCurrentIndex(dlg.cmb_level.findData(2)); pump()
    chk(ticked() == ["가1.jpg", "가3.jpg", "가4.jpg"], "B 닮은 정도를 바꿔도 같은 묶음은 그대로", str(ticked()))
    # ── C ──
    lg = dlg.lst_groups

    def box(s):
        ix = dlg.model.index(grow(s))
        o = QStyleOptionViewItem(); o.initFrom(lg); o.rect = lg.visualRect(ix)
        o.features = QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator | QStyleOptionViewItem.ViewItemFeature.HasDisplay
        r = lg.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, o, lg)
        QTest.mouseClick(lg.viewport(), Qt.MouseButton.LeftButton, pos=r.center()); pump()

    st = lambda s: CK(dlg.model.index(grow(s)).data(Qt.ItemDataRole.CheckStateRole))
    chk(st("가") == CK.Checked and st("나") == CK.Unchecked, "C 묶음 칸의 처음 상태")
    box("나")
    chk(ticked()[:3] == ["가1.jpg", "가3.jpg", "가4.jpg"] and ticked()[3:] == ["나2.jpg", "나3.jpg"] and st("나") == CK.Checked, "C 켜면 남길 사진만 빼고 모두", str(ticked()))
    go("나"); dlg.lst_photos.setCurrentRow(row("나3.jpg")); dlg.lst_photos.setFocus(); QTest.keyClick(dlg.lst_photos, Qt.Key.Key_Space); pump()
    chk(st("나") == CK.PartiallyChecked, "C 일부만이면 반 체크")
    box("나")
    chk(st("나") == CK.Checked and "나3.jpg" in ticked(), "C 반 체크에서 누르면 모두", "%s %s" % (st("나"), ticked()))
    box("나")
    chk(st("나") == CK.Unchecked and not any(n.startswith("나") for n in ticked()), "C 끄면 모두 해제")
    box("가"); box("가")
    chk(ticked() == ["가1.jpg", "가3.jpg", "가4.jpg"], "C 사람이 정한 남길 사진은 묶음 칸으로도 체크되지 않는다", str(ticked()))

    # ── D ──
    def wheel(dy, n=1, ctrl=False, gap=0.14, phase=Qt.ScrollPhase.NoScrollPhase, x=.75, y=.3):
        for _ in range(n):
            pt = QPointF(v.width() * x, v.height() * y)
            QApplication.sendEvent(v, QWheelEvent(pt, v.mapToGlobal(pt), QPoint(), QPoint(0, dy), Qt.MouseButton.NoButton,
                                                  Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier, phase, False))
            app.processEvents(); time.sleep(gap)

    go("나")
    dlg.lst_photos.setCurrentRow(row("나2.jpg")); pump(lambda: not v.missing())
    time.sleep(.35); wheel(-120)
    chk(cur() == "나3.jpg" and v.zoom == 1.0 and v._p[1].endswith("나3.jpg"), "D 아래로 한 칸 = 아래 사진", cur())
    time.sleep(.3); wheel(120)
    chk(cur() == "나2.jpg", "D 위로 한 칸 = 위 사진", cur())
    order = [name(g[0])[0] for g in dlg.groups]
    k = order.index("나")
    if k + 1 < 3:
        time.sleep(.3); wheel(-120, 2)
        chk(dlg.lst_groups.currentIndex().row() == k + 1, "D 묶음 끝에서 더 굴리면 다음 묶음", str(dlg.lst_groups.currentIndex().row()))
        time.sleep(.3); wheel(120)
        chk(cur() == "나3.jpg", "D 위로 굴려 돌아오면 앞 묶음의 끝 사진", cur())
    go("가"); dlg.reset_keep(dlg._current_group()); dlg.lst_photos.setCurrentRow(row("가2.jpg")); pump(lambda: not v.missing())
    c0, cell = v.center, v._cells()[0][1]
    pt = QPointF(v.width() * .8, v.height() * .5)
    img = v._img[1]
    at = lambda: ((pt.x() - cell.center().x()) / (img.width() * v._scale(img, cell)) + v.center.x(), (pt.y() - cell.center().y()) / (img.height() * v._scale(img, cell)) + v.center.y())
    # 세로는 그림이 칸보다 낮은 동안 가운데로 잡히므로 가로로 잰다
    a0 = at(); wheel(120, 13, ctrl=True, gap=0, x=.8, y=.5); a1 = at()
    chk(v.zoom > 5 and abs(a0[0] - a1[0]) < .01 and cur() == "가2.jpg", "D Ctrl+휠 = 마우스 자리 중심 확대(사진은 그대로)", "%s %s %s" % (v.zoom, a0, a1))
    wheel(-120, 1, gap=0)
    chk(cur() == "가2.jpg", "D 확대하고 바로 남은 휠은 사진을 넘기지 않는다")
    time.sleep(.35); z, c = v.zoom, QPointF(v.center); wheel(-120)
    chk(cur() == "가3.jpg" and v.zoom == z and v.center == c, "D 확대한 채 넘겨도 배율·자리 그대로", "%s %s" % (cur(), v.zoom))
    QTest.mouseDClick(v, Qt.MouseButton.LeftButton, pos=pt.toPoint())
    go("가"); dlg.lst_photos.setCurrentRow(row("가2.jpg")); time.sleep(.4)
    wheel(-37, 40, gap=.008)
    chk(cur() == "가3.jpg", "D 터치패드 작은 값 한 손짓(40건) = 한 장", cur())
    time.sleep(.4); wheel(-120, 8, gap=.02, phase=Qt.ScrollPhase.ScrollMomentum)
    chk(cur() == "가3.jpg", "D 관성으로는 넘기지 않는다", cur())
    time.sleep(.4); wheel(-120)
    chk(cur() == "가4.jpg", "D 그 뒤 보통 휠은 바로 듣는다", cur())
    # ── E ──
    dlg._uncheck_all()
    go("가"); right("가2.jpg", "남길 사진으로"); box("나")
    asked.clear()
    QTest.mouseClick(dlg.btn_del, Qt.MouseButton.LeftButton); pump(lambda: len(list(tmp.glob("*.jpg"))) == 4)
    left = sorted(p.name for p in tmp.glob("*.jpg"))
    chk(left == ["가2.jpg", "나1.jpg", "다1.jpg", "다2.jpg"], "E 여러 묶음을 한 번에 — 남길 사진은 남는다", str(left))
    chk(len(asked) == 1 and "2묶음" in asked[0] and "5장" in asked[0], "E 확인 창에 묶음 수·장수", str(asked))
    pump(); chk(len(dlg.groups) == 1 and not dlg.checked, "E 한 장 남은 묶음은 빠진다", str(len(dlg.groups)))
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
        if own.name == "polypdf_photo_keep_%d" % os.getpid():
            shutil.rmtree(own, ignore_errors=True)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
