# -*- coding: utf-8 -*-
"""261211-154(응답성 SOT §9.2, 점검 261211-153): 누를 때마다 부모를 주고 새로 짓는 팝업 메뉴는 닫힌 뒤 지운다.

종전 `QMenu(self)`·`CtxMenu(self)` 를 `exec()` 만 하고 지우지 않아, 부모(메인창·썸네일 줄·명함찾기 창)가 사는 동안
누를 때마다 메뉴·하위 메뉴·`QActionGroup` 이 하나씩 쌓였다. 한 길은 `viewer/modal_util.run_menu(m, 자리)`.
실제 앱의 길을 다섯 번씩 열고(메뉴 `exec` 는 바로 돌아오게) 부모 아래 메뉴 수가 늘지 않는지 본다 — 수정 전 코드는 B~F 가 실패.

A `run_menu` 가 exec 결과를 돌려주고 메뉴를 지운다
B 썸네일 줄(`MiniStrip`) 우클릭
C 서명 자리 옵션 메뉴(`MainWindow._sign_draft_menu` — 안의 `QActionGroup` 도)
D PDF 썸네일창 우클릭(`ThumbsList._on_list_menu` — '변환 ▸' 하위 메뉴까지)
E 리본 탭 줄 우클릭(`Ribbon.contextMenuEvent`)
F 명함찾기 창 '+' 메뉴(가짜 빈 명단 — 명함 SOT §2.1)
"""
import os, sys, time, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPoint, Qt
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2
from PyQt6.QtGui import QActionGroup, QContextMenuEvent
from PyQt6.QtWidgets import QApplication, QMenu, QWidget, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_menu_cleanup_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="polypdf_menu154_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "메뉴 지우기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
fails = []
N = 5


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def flush_deletes():
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app.processEvents()


def count(w):
    return len(w.findChildren(QMenu)), len(w.findChildren(QActionGroup))


def repeat(w, fn):
    """fn 을 N 번 — 메뉴 exec 는 바로 None. 첫 번 뒤와 마지막 뒤의 (메뉴, 묶음) 수."""
    real = QMenu.exec
    QMenu.exec = lambda self, *a, **k: None
    try:
        fn(); flush_deletes()
        c0 = count(w)
        for _ in range(N - 1):
            fn()
        flush_deletes()
        return c0, count(w)
    finally:
        QMenu.exec = real


try:
    # ── A ──
    from viewer import modal_util
    host = QWidget()
    sentinel = object()
    real = QMenu.exec
    QMenu.exec = lambda self, *a, **k: sentinel
    try:
        got = [modal_util.run_menu(QMenu(host), QPoint(0, 0)) for _ in range(N)]
    finally:
        QMenu.exec = real
    flush_deletes()
    chk(all(g is sentinel for g in got) and count(host)[0] == 0,
        "A run_menu 는 exec 결과를 돌려주고 닫힌 메뉴를 지운다", "%r" % (count(host),))

    # ── B ──
    pdf = Path(fx.text_pdf())
    from viewer.widgets.strip import MiniStrip
    st = MiniStrip("t")
    st.resize(300, 200); st.show(); pump(0.2)
    st.add_item(str(pdf))
    pump(0.2)
    it = st.list.item(0)
    pos = st.list.visualItemRect(it).center() if it is not None else QPoint(5, 5)
    c0, c1 = repeat(st, lambda: st._show_menu(pos))
    chk(it is not None and c1 == c0, "B 썸네일 줄 우클릭 %d번 — 줄 아래 메뉴 수 그대로" % N, "%r → %r" % (c0, c1))

    # ── C~E: 실제 MainWindow ──
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    fx.autotag_off(mw)
    mw.show()
    mw.open_pdf(pdf); pump(0.5)
    fx.wait_main_open(mw)
    pump(0.5)

    from viewer import sign_drafts
    cur = mw.main_view.current_file()
    sign_drafts.set_drafts(cur, [{"page": 0, "rect": [40, 40, 200, 90], "kind": "sign"}])
    did = sign_drafts.drafts(cur)[0]["id"]
    c0, c1 = repeat(mw, lambda: mw._sign_draft_menu(mw.main_view, did, QPoint(0, 0)))
    chk(c1 == c0, "C 서명 자리 옵션 메뉴 %d번 — 메인창 아래 메뉴·QActionGroup 수 그대로" % N, "%r → %r" % (c0, c1))
    sign_drafts.clear(cur)

    th = mw.page_thumbs
    pump(0.3)
    if th.list.count():
        th.list.setCurrentRow(0)
        th.list.item(0).setSelected(True)
    tpos = th.list.visualItemRect(th.list.item(0)).center() if th.list.count() else QPoint(5, 5)
    c0, c1 = repeat(mw, lambda: th._on_list_menu(tpos))
    chk(th.list.count() > 0 and c1 == c0, "D PDF 썸네일창 우클릭 %d번 — '변환 ▸' 까지 메뉴 수 그대로" % N,
        "%r → %r (쪽 %d)" % (c0, c1, th.list.count()))

    rb = mw._ribbon

    def _rb():
        p = QPoint(2, 2)
        rb.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, rb.mapToGlobal(p)))
    c0, c1 = repeat(mw, _rb)
    chk(c1 == c0, "E 리본 우클릭 %d번 — 메인창 아래 메뉴 수 그대로" % N, "%r → %r" % (c0, c1))

    # ── F: 명함찾기 창(가짜 빈 명단) ──
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    dlg = BizcardFindDialog(mw)
    pump(0.3)
    c0, c1 = repeat(dlg, lambda: dlg.plus_menu(cards=[]))
    chk(c1 == c0, "F 명함찾기 '+' 메뉴 %d번 — 창 아래 메뉴 수 그대로" % N, "%r → %r" % (c0, c1))
    dlg.close(); dlg.deleteLater()
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("FAILURES: %d" % len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
