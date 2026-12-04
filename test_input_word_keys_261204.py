# -*- coding: utf-8 -*-
"""261204-26: Word 와 맞춘 키 (입력 장치 SOT §3.2.6 · §3 표).

사용자 지시: "우리 프로그램에 있는 기능이 다음이 웹페이지에 있는 word 단축키와 차이가 있는지 비교 검토해"
사용자 결정: F1 도움말 · Ctrl+W 닫기 · Ctrl+Shift+F5 책갈피 · 본문 Ctrl+A · Ctrl+O↔Ctrl+Shift+O 맞바꿈.

A. 실제 Ctrl+O → 파일 열기(action_open_pdf), Ctrl+Shift+O → 폴더 열기(action_open_folder)
B. 실제 F1 → 사용법 창(HelpDialog)
C. 실제 Ctrl+Shift+F5 → 책갈피 추가(Ctrl+B 와 같은 함수), Ctrl+B 도 그대로
D. 본문 실제 Ctrl+A → 지금 쪽 글 전체가 선택 글(_sel_text) · 그 뒤 Ctrl+C 로 클립보드
E. 실제 Ctrl+W → 본문이 빈다(썸네일도) · 편집 모드여도 저장 안 한 변경이 없으면 닫는다 · 있으면 닫지 않음 · 빈 본문이면 아무 일 없음
F. 기본 키 겹침 없음 · 다른 id 가 Ctrl+Shift+F5 를 쓰면 두 번째 키를 붙이지 않는다
G. 설정 판 18 — 옛 기본값 그대로면 맞바꿈, 사용자가 바꾼 값은 그대로, 새 키가 겹치면 비움
수정 전 코드: Ctrl+O 가 폴더 열기, F1·Ctrl+W·Ctrl+Shift+F5·본문 Ctrl+A 는 아무 일 없음, 판 18 없음.
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QApplication, QFileDialog
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_word_keys_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "Word 와 맞춘 키", echo=False)   # §14.7.2 의 6
fails = []
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NOMOD = Qt.KeyboardModifier.NoModifier


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms=300):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)


def wait(cond, ms=8000):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        if cond():
            return True
        app.processEvents(); QTest.qWait(20)
    return cond()


seen = []


def press(k, mod, target):
    seen.clear()
    target.setFocus(); spin(40)
    QTest.keyClick(QApplication.focusWidget() or target, k, mod)
    spin(150)
    return [s for s in seen]


# 대화상자는 띄우지 않는다 — 누가 불렸는지만
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
from viewer import key_actions as _ka
_ka.add_bookmark = lambda mw_: seen.append("bm")       # 창이 만들어지기 전에(대상 함수를 그때 묶는다)
import viewer.widgets.help_dialog as _hd


class _FakeHelp:
    def __init__(self, *a, **k):
        seen.append("help")

    def exec(self):
        return 0


_hd.HelpDialog = _FakeHelp

errs = []
sys.excepthook = lambda t, v, tb: errs.append(f"{t.__name__}: {v}")
root = Path(tempfile.mkdtemp(prefix="polypdf_word_keys_"))
mw = None
try:
    import test_fixtures as _TFX; _TFX.autotag_off()
    pdf = root / "three.pdf"
    d = fitz.open()
    for k in range(3):
        pg = d.new_page()
        pg.insert_text((50, 80), f"alpha beta page {k + 1}")
        pg.insert_text((50, 110), "gamma delta")
    d.save(str(pdf)); d.close()

    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); mw.activateWindow(); app.processEvents()
    spin(400)
    mv = mw._mv[0]
    mw._sc_act_open.triggered.connect(lambda *_: seen.append("open_folder"))
    mw._sc_act_open_file.triggered.connect(lambda *_: seen.append("open_file"))

    # ── E0 빈 본문 Ctrl+W ──
    chk(mw._close_active_file() is False if hasattr(mw, "_close_active_file") else False,
        "E0 빈 본문 — 닫기는 아무 일 없음")

    mw.open_pdf(pdf)
    _TFX.wait_main_open(mw)                           # §14.7.2 의 28
    chk(wait(lambda: mv._doc is not None), "0 PDF 열림")
    spin(300)
    tgt = mv.view

    # ── A 열기 ──
    chk("open_file" in press(Qt.Key.Key_O, CTRL, tgt) and "open_folder" not in seen, "A1 Ctrl+O → 파일 열기", repr(seen))
    chk("open_folder" in press(Qt.Key.Key_O, CTRL | SHIFT, tgt) and "open_file" not in seen,
        "A2 Ctrl+Shift+O → 폴더 열기", repr(seen))

    # ── B F1 ──
    chk("help" in press(Qt.Key.Key_F1, NOMOD, tgt), "B1 F1 → 사용법 창", repr(seen))

    # ── C 책갈피 ──
    chk(press(Qt.Key.Key_F5, CTRL | SHIFT, tgt) == ["bm"], "C1 Ctrl+Shift+F5 → 책갈피 추가", repr(seen))
    chk(press(Qt.Key.Key_B, CTRL, tgt) == ["bm"], "C2 Ctrl+B 도 그대로", repr(seen))

    # ── D 본문 Ctrl+A ──
    mv.clear_text_selection()
    press(Qt.Key.Key_A, CTRL, tgt)
    st = getattr(mv, "_sel_text", "")
    chk("alpha" in st and "delta" in st, "D1 본문 Ctrl+A → 지금 쪽 글 전체 선택", repr(st))
    QApplication.clipboard().setText("")
    press(Qt.Key.Key_C, CTRL, tgt)
    chk("alpha" in QApplication.clipboard().text() and "delta" in QApplication.clipboard().text(),
        "D2 그 뒤 Ctrl+C → 클립보드", repr(QApplication.clipboard().text()))

    # ── E Ctrl+W ──
    mw.bookmark_tree.btn_edit.setChecked(True); spin(200)     # 편집 모드(앱 기본 시작 모드)
    mw._edit_dirty = True
    press(Qt.Key.Key_W, CTRL, tgt)
    chk(mv._doc is not None, "E1 저장 안 한 편집이 있으면 Ctrl+W 로 닫지 않는다")
    mw._edit_dirty = False
    press(Qt.Key.Key_W, CTRL, tgt)
    chk(mv._doc is None and not mv._is_image, "E2 Ctrl+W → 본문 파일 닫힘(편집 모드·변경 없음)")
    chk(getattr(mw.page_thumbs, "_doc", None) is None, "E3 썸네일도 비움", repr(getattr(mw.page_thumbs, "_doc", None)))
    chk(mw.isVisible(), "E4 창은 남는다")

    # ── F 겹침·두 번째 키 ──
    sd = mw._sc_defs
    keys = {}
    for sid, m in sd.items():
        if m[1]:
            keys.setdefault(QKeySequence(m[1]).toString(), []).append(sid)
    dup = {k: v for k, v in keys.items() if len(v) > 1}
    chk(not dup, "F1 기본 키 겹침 없음", repr(dup))
    chk(sd["open_file"][1] == "Ctrl+O" and sd["open_folder"][1] == "Ctrl+Shift+O"
        and sd["close_file"][1] == "Ctrl+W" and sd["help"][1] == "F1", "F2 기본 키 표")
    alts = [k.toString() for k in mw._sc_with_alt("add_bookmark", QKeySequence("Ctrl+B"))]
    chk("Ctrl+Shift+F5" in alts, "F3 기본 Ctrl+B 면 Ctrl+Shift+F5 도", repr(alts))
    mw._prefs.setdefault("shortcuts", {})["merge"] = "Ctrl+Shift+F5"
    alts2 = [k.toString() for k in mw._sc_with_alt("add_bookmark", QKeySequence("Ctrl+B"))]
    chk("Ctrl+Shift+F5" not in alts2, "F4 다른 id 가 Ctrl+Shift+F5 면 붙이지 않는다", repr(alts2))
    mw._prefs["shortcuts"].pop("merge", None)

    # ── G 설정 판 18 ──
    from viewer import settings_store as ss
    g1 = ss._migrate({"schema_version": 17, "preferences": {"shortcuts": {"open_folder": "Ctrl+O", "open_file": "Ctrl+Shift+O"}}})
    sc1 = g1["preferences"]["shortcuts"]
    chk(g1["schema_version"] >= 18 and sc1["open_file"] == "Ctrl+O" and sc1["open_folder"] == "Ctrl+Shift+O",
        "G1 옛 기본값 그대로면 맞바꿈", repr(sc1))
    g2 = ss._migrate({"schema_version": 17, "preferences": {"shortcuts": {"open_folder": "Ctrl+Alt+F", "open_file": "Ctrl+Shift+O"}}})
    sc2 = g2["preferences"]["shortcuts"]
    chk(sc2["open_folder"] == "Ctrl+Alt+F" and sc2["open_file"] == "Ctrl+O", "G2 사용자가 바꾼 키는 그대로", repr(sc2))
    g3 = ss._migrate({"schema_version": 17, "preferences": {"shortcuts": {"merge": "Ctrl+O", "open_file": "Ctrl+Shift+O",
                                                                          "quit": "Ctrl+W", "save_as": "F1"}}})
    sc3 = g3["preferences"]["shortcuts"]
    chk(sc3["open_file"] == "Ctrl+Shift+O" and sc3["close_file"] == "" and sc3["help"] == "",
        "G3 새 키가 사용자 키와 겹치면 옮기지 않음·비움", repr(sc3))
    chk(ss._migrate(dict(g1)) == g1, "G4 다시 돌려도 같다")

    chk(not errs, "처리되지 않은 예외 없음", repr(errs[:3]))
except Exception as e:
    import traceback; traceback.print_exc()
    chk(False, "검사 중 예외", repr(e))
finally:
    try:
        mw.close()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("FAILS:", len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
