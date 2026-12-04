# -*- coding: utf-8 -*-
"""261203-5(텍스트 창 SOT §11.1·§11.5·§11.6·§11.7, 디자인 SOT §2.8.8): 텍스트 창·번역 손보기.

사용자 지시(2026-12-03) — 본문 초록 강조를 옅게 · 텍스트 창 강조가 한 줄뿐 → 본문 범위와 같게 · 나란히 두 칸 서로 따라 스크롤 ·
자간 등을 번역창에도 · 텍스트 창이 보이면 번역 켬(기본) · 보이게 될 때 50:50(나란히가 아니면 6:4 — 261203-9, 처음 7:3) · ▾ 메뉴에 방향 묶음,
번역창 위 고르개·설명 줄 없앰. 결정 — 저장된 '꺼짐' 은 한 번 켬, 그 뒤 기억.

실제 MainWindow · 실제 마우스(▾ 팝업 항목)·휠(`QWheelEvent`) 이벤트로 본다.
A 접힌 줄의 강조 — 원문 칸·번역창 모두 그 블록의 모든 화면 줄
B ▾ 메뉴 방향 묶음(실제 팝업) · 번역창 위 고르개·설명 줄 없음(두 칸 위 끝 같음)
C 줄간격·자간이 번역창 블록에도
D 나란히 — 원문 칸 휠 → 번역창이 같은 줄·같은 비율, 번역창 휠 → 원문 칸도, 되먹임 없음
E 기본 켬 · 설정 판 16 이 저장된 꺼짐을 한 번 켬(판 16 뒤 꺼짐은 그대로)
F 보이게 될 때 본문 : 오른쪽 = 50:50(나란히)·6:4(번역만, 261203-9), 보기를 바꾸면 다시
G 본문 강조 초록이 옅다(채움 알파 ≤ 40)
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent, QTextCursor, QFont
from PyQt6.QtWidgets import QApplication, QMenu, QComboBox, QLabel
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_tr_sync_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "번역창 손보기", echo=False)   # 검사 작성 SOT §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


def norm(p):
    return os.path.normcase(os.path.abspath(str(p or "")))


# ── E(앞) 설정 판 16 ──
from viewer import settings_store as ss
d = ss._migrate({"schema_version": 15, "preferences": {"text_translate": False}})
chk(d["preferences"]["text_translate"] is True and d["schema_version"] >= 16, "E 판 16 — 저장된 꺼짐을 한 번 켬", str(d))
d2 = ss._migrate({"schema_version": 16, "preferences": {"text_translate": False}})
chk(d2["preferences"]["text_translate"] is False, "E 판 16 뒤 사용자가 끈 것은 그대로")
d3 = ss._migrate({"schema_version": 15, "preferences": {}})
chk("text_translate" not in d3["preferences"], "E 값이 없으면 넣지 않는다(기본값이 켬)")

# ── G 본문 강조 색 ──
from viewer.widgets.main_view import MainView
bg, border = MainView._HL_STYLES["select"]
chk(bg.alpha() <= 40 and border.alpha() < 255, "G 본문 강조 초록이 옅다(채움 알파 ≤ 40, 테두리 반투명)", str((bg.alpha(), border.alpha())))

root = Path(tempfile.mkdtemp(prefix="polypdf_trsync_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    chk(mw._prefs.get("text_translate") is True, "E 새 설정의 기본 — 번역 켬", str(mw._prefs.get("text_translate")))
    chk(mw.text_panel.translate_enabled(), "E 텍스트 창 [번역] 이 켜진 채로 시작")
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    tp = mw.text_panel
    te = tp.edit
    pane = tp.tr_pane
    from viewer.study import offline_mt as _mt
    from viewer.widgets import translate_pane as _tpm
    have_models = _mt.engine_importable() and all(_mt.model_ready(p) for p in _mt.PAIRS)

    def wait_text(page, timeout=10.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if norm(tp._path) == norm(A) and tp._page == page and tp._rows:
                pump(40)
                return True
            time.sleep(0.01)
        return False

    def filled(timeout=60.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            pump(30)
            if pane._out and all(o != _tpm.PENDING for o in pane._out):
                pump(80)
                return True
        return False

    def pick_menu(btn, text):
        def _go():
            m = QApplication.activePopupWidget()
            if isinstance(m, QMenu):
                for a in m.actions():
                    if a.text() == text:
                        QTest.mouseClick(m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                                         m.actionGeometry(a).center())
                        return
                m.close()
        QTimer.singleShot(150, _go)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(btn.width() - 5, btn.height() // 2))
        pump(150)

    def ratio():
        sz = mw.splitter.sizes()
        a, b = sz[mw.splitter.indexOf(mw.main_split)], sz[mw.splitter.indexOf(mw.right_panel)]
        return a / float(a + b) if a + b else 0.0

    # ── F 폭 — 보이게 될 때 ──
    mw.act_toggle_search.setChecked(False); mw._sync_right_layout(); pump(80)
    mw._vm_text(); pump(200)
    chk(wait_text(0), "준비 — 텍스트 창이 p.1", str((tp._path, tp._page)))
    chk(abs(ratio() - 0.5) < 0.03, "F 텍스트 창이 보이게 될 때 나란히 — 본문 : 오른쪽 = 50:50", "%.3f" % ratio())
    pick_menu(tp.btn_tr, "번역만")
    pump(100)
    chk(abs(ratio() - 0.6) < 0.03, "F 번역만으로 바꾸면 6:4(261203-9)", "%.3f" % ratio())
    pick_menu(tp.btn_tr, "나란히 (원문 + 번역)")
    pump(100)
    chk(abs(ratio() - 0.5) < 0.03, "F 나란히로 바꾸면 다시 50:50", "%.3f" % ratio())
    sz = mw.splitter.sizes(); k = mw.splitter.indexOf(mw.right_panel); km = mw.splitter.indexOf(mw.main_split)
    sz[km] += 200; sz[k] -= 200; mw.splitter.setSizes(sz); pump(50)
    r_user = ratio()
    mw.search_tabs.setCurrentIndex((mw.search_tabs.indexOf(tp) + 1) % mw.search_tabs.count()); pump(100)
    chk(abs(ratio() - r_user) < 0.01, "F 다른 탭으로 가면 폭은 그대로", "%.3f / %.3f" % (ratio(), r_user))
    mw.search_tabs.setCurrentWidget(tp); pump(200)
    chk(abs(ratio() - 0.5) < 0.03, "F 텍스트 탭으로 돌아와 보이게 되면 다시 50:50", "%.3f" % ratio())

    # ── B 방향 묶음·위 끝 ──
    chk(not pane.findChildren(QComboBox) and not [w for w in pane.findChildren(QLabel) if w.isVisible()],
        "B 번역창 위 고르개·설명 줄이 없다")
    chk(pane.view.toolTip() == "" and pane.view.viewport().toolTip() == "", "B 번역창 본문에 풍선 도움말이 없다(261203-8)",
        pane.view.toolTip())
    y_te = te.mapTo(tp, QPoint(0, 0)).y(); y_pv = pane.view.mapTo(tp, QPoint(0, 0)).y()
    chk(abs(y_te - y_pv) <= 1, "B 원문 칸과 번역창이 같은 높이에서 시작", str((y_te, y_pv)))
    pick_menu(tp.btn_tr, "영어 → 한국어")
    chk(tp.translate_direction() == "en-ko" and tp._dir_actions["en-ko"].isChecked() and tp.translate_enabled(),
        "B ▾ 방향 묶음에서 '영어 → 한국어' — 그 방향·켜짐", tp.translate_direction())
    chk(mw._text_prefs_snapshot().get("text_translate_dir") == "en-ko", "B 방향이 설정에 남는다")
    chk(tp._tr_actions["side"].isChecked(), "B 보기 묶음 고른 것은 그대로(묶음이 따로)")
    pick_menu(tp.btn_tr, "자동")
    chk(tp.translate_direction() == "auto", "B '자동' 으로 되돌림")

    if not have_models:
        print("SKIP - A·C·D — 번역 모델(public\\mt)·엔진이 없다")
    else:
        # ── A 접힌 줄 강조 ──
        tp.set_view_scale(2.0); pump(80)
        chk(filled(), "A 준비 — 번역이 채워졌다")
        tp.select_line(0); pump(60)
        lines_te = te.document().findBlockByNumber(0).layout().lineCount()
        lines_pv = pane.view.document().findBlockByNumber(0).layout().lineCount()
        se = [x.cursor.blockNumber() for x in te.extraSelections()]
        sp = [x.cursor.blockNumber() for x in pane.view.extraSelections()]
        chk(lines_te >= 2, "A 준비 — 첫 줄(이은 문단)이 원문 칸에서 여러 화면 줄", str(lines_te))
        chk(se == [0] * lines_te, "A 원문 칸 — 블록의 모든 화면 줄을 칠한다", str((se, lines_te)))
        chk(sp == [0] * lines_pv, "A 번역창 — 블록의 모든 화면 줄을 칠한다", str((sp, lines_pv)))

        # ── C 스타일 ──
        tp.cmb_style.setCurrentIndex(tp.cmb_style.findData("body")); pump(20)
        tp.set_styles({"body": {"line_spacing": 2.0, "spacing_pt": 3.0}}); pump(80)   # 261204-31: '스타일 수정…' [확인] 과 같은 값
        blk = pane.view.document().findBlockByNumber(0)
        it = blk.begin()
        cf = it.fragment().charFormat() if not it.atEnd() else None
        chk(abs(blk.blockFormat().lineHeight() - 200.0) < 0.5, "C 줄간격 2.0 배가 번역창 블록에도",
            str(blk.blockFormat().lineHeight()))
        chk(cf is not None and abs(cf.font().letterSpacing() - 3.0) < 0.01, "C 자간 3pt 가 번역창 글자에도",
            str(cf.font().letterSpacing() if cf else None))

        # ── D 서로 따라 스크롤 ──
        tp.set_view_scale(3.0); pump(100)
        filled()
        esb, psb = te.verticalScrollBar(), pane.view.verticalScrollBar()
        chk(esb.maximum() > 100 and psb.maximum() > 100, "D 준비 — 두 칸 모두 스크롤할 자리", str((esb.maximum(), psb.maximum())))

        def wheel_on(view, dy, n):
            vp = view.viewport()
            c = QPointF(vp.rect().center())
            for _ in range(n):
                ev = QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                                 Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
                QApplication.sendEvent(vp, ev)
                pump(30)

        esb.setValue(esb.minimum()); pump(350)
        wheel_on(te, -120, 2); pump(100)
        ie, fe = tp._top_anchor(te); ip, fpv = tp._top_anchor(pane.view)
        chk(esb.value() > esb.minimum() and esb.value() < esb.maximum(), "D 준비 — 원문 칸이 중간쯤", str(esb.value()))
        chk(ie == ip and abs(fe - fpv) < 0.08, "D 원문 칸 휠 → 번역창 맨 위가 같은 줄·같은 비율", str(((ie, round(fe, 2)), (ip, round(fpv, 2)))))
        pump(350)
        v0 = esb.value()
        wheel_on(pane.view, -120, 2); pump(100)
        ie, fe = tp._top_anchor(te); ip, fpv = tp._top_anchor(pane.view)
        chk(esb.value() != v0 and ie == ip and abs(fe - fpv) < 0.08, "D 번역창 휠 → 원문 칸도 같은 줄·같은 비율",
            str((v0, esb.value(), (ie, round(fe, 2)), (ip, round(fpv, 2)))))
        a1, b1 = esb.value(), psb.value()
        pump(300)
        chk((esb.value(), psb.value()) == (a1, b1), "D 되먹임 없음 — 가만두면 두 칸 모두 멈춰 있다", str(((a1, b1), (esb.value(), psb.value()))))
        chk(tp._page == 0, "D 중간 스크롤로는 쪽이 넘어가지 않는다", str(tp._page))
    tp.tr_pane.shutdown()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
