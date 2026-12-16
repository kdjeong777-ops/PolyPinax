# -*- coding: utf-8 -*-
"""261211-159(형식 변환 SOT §2.1, 점검 261211-158 K1): 형식 하위 메뉴는 한 벌 — `PageThumbs.convert_menu`.

종전 `ConvertMixin.convert_format_menu` 가 같은 일(형식 목록·Word 없으면 흐리게)을 따로 만들었으나 부르는 곳이 없었다.
실제 MainWindow 의 썸네일 우클릭에서 '변환 (N쪽) ▸' 를 꺼내 본다 — 수정 전 코드는 A 가 실패.

A 형식 하위 메뉴를 만드는 곳은 `PageThumbs.convert_menu` 하나 — 다른 함수가 `ready_formats()` 로 메뉴를 짓지 않고, 죽은 `convert_format_menu` 없음
B 썸네일 우클릭 `저장 ▸` 의 '변환 (1쪽) ▸' = `convert.ready_formats()` 의 이름·차례 그대로(문서 번역 없음)
C Word 가 없는 PC(가짜) — 'MS Word 모듈 적용' 만 흐리고 까닭 풍선, 변환 창의 같은 형식 칸과 같은 규칙
D 형식을 누르면 `convertPagesRequested(고른 쪽, 그 형식)` 하나
E 메뉴를 닫으면 하위 메뉴도 함께 지워진다(-154 규칙 — 썸네일창 아래 메뉴 수 그대로)
"""
import ast, os, sys, time, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPoint
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_menu_one_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="polypdf_conv159_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "변환 메뉴 한 벌", echo=False)   # 검사 작성 SOT §14.7.2 의 6
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
ROOT = Path(__file__).resolve().parent
fails = []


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


try:
    # ── A ──
    makers = []
    for p in sorted((ROOT / "viewer").rglob("*.py")):
        if "_vendor" in p.parts:
            continue
        t = ast.parse(p.read_text(encoding="utf-8"))
        for f in ast.walk(t):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                s = ast.unparse(f)
                if "ready_formats(" in s and "Menu(" in s:
                    makers.append("%s:%s" % (p.relative_to(ROOT).as_posix(), f.name))
    from viewer import convert_controller
    chk(makers == ["viewer/widgets/thumbs_list.py:convert_menu"]
        and not hasattr(convert_controller.ConvertMixin, "convert_format_menu"),
        "A 형식 하위 메뉴를 짓는 곳은 PageThumbs.convert_menu 하나(죽은 convert_format_menu 없음)", str(makers))

    # ── B~E: 실제 MainWindow 썸네일 우클릭 ──
    from viewer import convert as cv
    from viewer.i18n import tr
    from viewer.widgets.ctx_menu import find_action
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    fx.autotag_off(mw)
    mw.show()
    mw.open_pdf(Path(fx.text_pdf())); pump(0.5)
    fx.wait_main_open(mw)
    pump(0.5)
    th = mw.page_thumbs
    th.list.setCurrentRow(0)
    th.list.item(0).setSelected(True)
    pos = th.list.visualItemRect(th.list.item(0)).center()

    def open_menu():
        shown = []
        real = QMenu.exec
        QMenu.exec = lambda self, *a, **k: shown.append(self)
        try:
            th._on_list_menu(pos)
        finally:
            QMenu.exec = real
        top = shown[0] if shown else None
        a = find_action(top, tr('변환 ({n}쪽)').format(n=1)) if top is not None else None
        return top, (a.menu() if a is not None else None)

    want = [tr(f.label) for f in cv.ready_formats()]
    top, sub = open_menu()
    got = [a.text() for a in sub.actions() if not a.isSeparator()] if sub else []
    chk(got == want and not any(f.group == "translate" for f in cv.ready_formats()),
        "B 썸네일 '변환 (1쪽) ▸' = ready_formats 이름·차례(문서 번역 없음)", "%s / %s" % (got, want))

    real_av = cv.available
    cv.available = lambda k: k != "docx_word"
    try:
        top, sub = open_menu()
        dis = {a.text(): a.toolTip() for a in (sub.actions() if sub else []) if not a.isEnabled()}
    finally:
        cv.available = real_av
    word = next((tr(f.label) for f in cv.ready_formats() if f.key == "docx_word"), None)
    chk(word is not None and list(dis) == [word] and dis[word] == tr(cv.WORD_REQUIRED),
        "C Word 없는 PC — 'MS Word 모듈 적용' 만 흐리고 까닭 풍선(변환 창과 같은 규칙)", repr(dis))

    sent = []
    th.convertPagesRequested.connect(lambda ps, k: sent.append((list(ps), k)))
    top, sub = open_menu()
    first = cv.ready_formats()[0]
    a0 = next((a for a in sub.actions() if a.text() == tr(first.label)), None) if sub else None
    if a0 is not None:
        a0.trigger()
    pump(0.2)
    chk(sent == [([0], first.key)], "D 형식을 누르면 convertPagesRequested(고른 쪽, 형식) 하나", repr(sent))

    flush_deletes()
    n0 = len(mw.findChildren(QMenu))
    for _ in range(3):
        top, sub = open_menu()
        top.deleteLater()
    flush_deletes()
    chk(len(mw.findChildren(QMenu)) == n0, "E 썸네일 메뉴를 지우면 '변환 ▸' 하위도 함께 지워진다",
        "%d → %d" % (n0, len(mw.findChildren(QMenu))))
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
