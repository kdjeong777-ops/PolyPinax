# -*- coding: utf-8 -*-
"""261211-83(노트 SOT §5.2·§7.1·§8.1·§8.2, 디자인 SOT §2.5, 사용자 지시·결정 '한 줄 흐름'): 노트창 머리.

A [프로젝트 ▾](굵게) → 하위 칩 `› 이름 ×` → 간격 → 굵은 '해시태그' + '+' 입력 칸(261211-86) → 태그 칩 — 한 흐름 줄, 넓으면 한 줄·좁으면 그 차례로 줄바꿈
B 접힌 APA 한 줄을 두 번 누르면(실제 마우스) 서지를 클립보드에 + 상태 줄 알림
실제 `MainWindow`(노트 켬)·`NotesController` 오프스크린, 시험 설정 폴더. 수정 전 코드: 실패.
"""
import os, sys, time, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_head_meta_83")
from PyQt6.QtCore import QStandardPaths, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 머리 83", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=8.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


rc = 1
try:
    from viewer.app import MainWindow
    tmp = Path(tempfile.mkdtemp(prefix="note83_"))
    pdf = tmp / "head83.pdf"
    shutil.copy(fx.text_pdf(), pdf)
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); pump()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    ctl = mw._notes_ctl
    mw.open_pdf(pdf)
    fx.wait_main_open(mw)                                  # 검사 작성 SOT §14.7.2 의 28
    mw.act_toggle_search.setChecked(True)
    mw.search_tabs.setCurrentWidget(ctl.pane); pump()
    ctl.doc_changed()
    pump(lambda: ctl._loaded_for == str(pdf) and not ctl.pane.editor.isReadOnly(), 8)
    pane = ctl.pane
    shown = []
    _sm = mw.status.showMessage
    mw.status.showMessage = lambda text, ms=0: (shown.append(str(text)), _sm(text, ms))[1]

    # ── A ──
    try:
        pane.tags.inp.setText("tagA83, tagB83")
        pane.tags.inp.returnPressed.emit(); pump(timeout=0.3)
        pane.projects.set_projects([{"project_id": "p83", "name": "APT83"}], ["p83"]); pump(timeout=0.2)
        meta = getattr(pane, "meta", None)
        chk(meta is not None, "A0 프로젝트·태그가 한 흐름 줄(MetaRow)")
        btn, inp = pane.projects.btn, pane.tags.inp
        ib = getattr(pane.tags, "box", inp)                  # 261211-86: 라벨+칸 한 묶음
        pch = list(pane.projects._chips)
        tch = [c for c in pane.tags._chips if "83" in c.text()]
        lbl = getattr(pane.tags, "lbl", None)
        chk(lbl is not None and lbl.text() == "해시태그" and lbl.font().bold() and inp.placeholderText() == "+"
            and lbl.mapTo(ib, lbl.rect().topLeft()).x() < inp.x(),
            "A1 굵은 '해시태그' 라벨 + 칸 안내 글 '+'(261211-86)", repr((lbl.text() if lbl else None, inp.placeholderText())))
        chk(btn.font().bold(), "A2 [프로젝트] 글자 굵게")
        chk(len(pch) == 1 and pch[0].text().startswith("› ") and "border-left" in pch[0].styleSheet(),
            "A3 프로젝트 이름은 하위 칩(› ·왼쪽 세로 줄 — 태그 칩과 다른 꼴)", repr([c.text() for c in pch]))
        if meta is not None:
            order = [meta.flow.itemAt(i).widget() for i in range(meta.flow.count())]
            want = [btn] + pch + [meta.gap, ib] + list(pane.tags._chips)
            chk(order == want, "A4 차례: [프로젝트] → 하위 칩 → 간격 → 해시태그 칸 → 태그 칩",
                str([getattr(w, "objectName", lambda: "?")() for w in order]))
        # 넓게: 한 줄
        mw.resize(1900, 900); pump(timeout=0.4)
        pane.setFixedWidth(900); pump(timeout=0.4)
        cy = [w.geometry().center().y() for w in [btn, ib] + pch + tch]      # 높이가 달라 위끝은 1~2px 어긋난다 — 가운데로
        chk(max(cy) - min(cy) <= 3 and btn.x() < pch[0].x() < ib.x() < min(c.x() for c in tch),
            "A5 넓으면 한 줄, 왼쪽부터 프로젝트·하위 칩·입력 칸·태그 칩", str((btn.geometry(), ib.geometry(), [c.geometry() for c in pch + tch])))
        # 좁게: 그 차례로 줄바꿈(읽는 차례 = 흐름 차례)
        pane.setFixedWidth(230); pump(timeout=0.4)
        seq = [btn] + pch + [ib] + tch
        pos = [(w.y(), w.x()) for w in seq]
        rows = [w.geometry().center().y() // 12 for w in seq]
        pos = [(r, w.x()) for r, w in zip(rows, seq)]
        chk(pos == sorted(pos) and len(set(rows)) > 1, "A6 좁으면 같은 차례로 줄을 바꿈", str(pos))
        pane.setMinimumWidth(0); pane.setMaximumWidth(16777215); pump(timeout=0.3)
    except Exception:
        import traceback; traceback.print_exc(); fails.append("A 예외")

    # ── B ──
    try:
        txt = "Kim, J. (2024). Head test 83. Journal, 1(2), 3-4."
        pane.apa.btn_fold.setChecked(False)
        pane.apa.set_value(txt); pump(timeout=0.2)
        QApplication.clipboard().setText("before83")
        lbl = pane.apa.lbl_short
        chk(lbl.isVisible(), "B0 접힌 서지 한 줄이 보임")
        shown.clear()
        QTest.mouseDClick(lbl, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, lbl.height() // 2))
        pump(timeout=0.3)
        chk(QApplication.clipboard().text() == txt, "B1 두 번 누르면 서지를 클립보드에", repr(QApplication.clipboard().text()))
        chk(any("서지를 복사" in s for s in shown) and pane.lbl_notice.isHidden(), "B2 상태 줄 알림(노트창 알림 줄은 비어 있음)", repr(shown[-3:]))
        chk(not pane.apa.btn_fold.isChecked(), "B3 두 번 눌러도 펼치지 않음")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("B 예외")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
