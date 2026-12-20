# -*- coding: utf-8 -*-
"""261211-213: 명령 찾기 Ctrl+Shift+P (입력 장치 SOT §3.2.9).

A. 실제 Ctrl+Shift+P → 창, 글 입력 → 걸러짐, Enter → 그 명령이 실행되고 커서는 앞 자리로 · Esc 닫기
B. 목록 = 리본 카탈로그(숨은 것 뺌) + 단추 없는 단축키 · 줄마다 자리·지금 키(바꾼 키)
C. 꺼진 명령은 흐리게 — Enter·누름에 실행 안 됨, 창도 안 닫힘 · 연 뒤 꺼져도 실행 안 됨
D. 초성·조합 중 글자·낱말 여럿 · E. 사진 모드에서 뺀 명령은 없고 PDF 전용 단축키는 흐림
수정 전 코드: 키를 눌러도 아무 창도 없다.
"""
import os, sys, tempfile, shutil, time, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QInputMethodEvent
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_cmdfind_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "명령 찾기", echo=False)
import test_fixtures as fx
fx.autotag_off()
fails, errs = [], []


def hook(t, v, tb):
    import traceback
    errs.append("".join(traceback.format_exception(t, v, tb))[-600:])


sys.excepthook = hook
CS = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8, ms=15):
    for _ in range(n):
        app.processEvents(); QTest.qWait(ms)


root = Path(tempfile.mkdtemp(prefix="polypdf_cmdfind_"))
try:
    src = root / "doc.pdf"
    shutil.copy(fx.text_pdf(), src)
    from viewer.app import MainWindow
    mw = MainWindow()
    mw.resize(1300, 850); mw.show(); mw.activateWindow(); spin()
    mw.open_pdf(str(src)); fx.wait_main_open(mw); spin(15)

    def finder():
        for w in QApplication.topLevelWidgets():
            if w.objectName() == "commandFinder" and w.isVisible():
                return w
        return None

    def open_finder():
        QTest.keyClick(QApplication.focusWidget() or mw, Qt.Key.Key_P, CS); spin(6)
        return finder()

    def ime(w, text, pre=False):
        ev = QInputMethodEvent(text, []) if pre else QInputMethodEvent()
        if not pre:
            ev.setCommitString(text)
        QApplication.sendEvent(w, ev); spin(2)

    def cur(f):
        it = f.list.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole).cid if it is not None else None

    tree = mw.bookmark_tree.tree
    tree.setFocus(); spin(3)
    f = open_finder()
    chk(f is not None, "A Ctrl+Shift+P → 창이 뜬다")
    if f is None:
        raise SystemExit
    chk(f.edit.hasFocus(), "A 커서는 찾기 칸")

    # B
    ids = [c.cid for c in f.commands]
    cat, _ = mw.ribbon_catalog()
    want = [c for _t, l in cat for c in l if c in mw._cmds and mw._cmds[c].isVisible()]
    chk(set(want) <= set(ids), "B 보이는 리본 명령은 모두 있다", str(set(want) - set(ids)))
    hidden = [c for c, a in mw._cmds.items() if not a.isVisible()]
    chk(hidden and not (set(hidden) & set(ids)), "B 숨은 명령은 없다", str(set(hidden) & set(ids)))
    chk(len(ids) == len(set(ids)), "B 같은 명령이 두 번 없다", str([i for i in ids if ids.count(i) > 1]))
    chk("key:goto_page" in ids and "key:print" not in ids and "key:command_find" not in ids, "B 단추 없는 단축키만 따로")
    by = {c.cid: c for c in f.commands}
    chk(by["view.split"].key == "Ctrl+2" and by["view.split"].place == "보기", "B 자리·키", str((by["view.split"].key, by["view.split"].place)))
    chk(not any(c.cid.startswith("mark.") for c in f.commands), "B 그룹 표시는 명령이 아니다")
    chk(any(c.name.endswith("› 서명 확정") for c in f.commands), "B 하위 메뉴 안 명령도")

    # A — 실행
    ime(f.edit, "쪽 번호")
    chk(cur(f) == "key:goto_page", "A 이름 일부로 걸러 첫 줄", str(cur(f)))
    got = []
    obj = mw._sc_objs["goto_page"][1]
    obj.activated.connect(lambda: got.append(QApplication.focusWidget()))
    mw._goto_page_focus = lambda: None
    QTest.keyClick(f.edit, Qt.Key.Key_Return); spin(12)
    chk(len(got) == 1 and finder() is None, "A Enter → 그 단축키와 같은 길로 한 번, 창 닫힘", str(got))
    tree.setFocus(); spin(3)
    f = open_finder()
    from viewer import key_actions as ka
    kinds = []
    orig = ka.copy_path
    by = {c.cid: c for c in f.commands}
    by["key:copy_path"].run = lambda: kinds.append(ka.focus_kind(mw)[0])
    ime(f.edit, "경로 복사")
    QTest.keyClick(f.edit, Qt.Key.Key_Return); spin(12)
    chk(kinds == ["tree"], "A 실행할 때 커서는 열기 전 자리(책갈피창)", str(kinds))
    f = open_finder()
    QTest.keyClick(f.edit, Qt.Key.Key_Escape); spin(4)
    chk(finder() is None, "A Esc 닫기")

    # C
    f = open_finder()
    ime(f.edit, "앞으로")
    rows = [f.list.topLevelItem(i) for i in range(f.list.topLevelItemCount())]
    r = [x for x in rows if x.data(0, Qt.ItemDataRole.UserRole).cid == "view.forward"]
    chk(len(r) == 1 and r[0].isDisabled(), "C 갈 곳 없는 앞으로는 흐리다")
    ran = []
    mw._cmds["view.forward"].triggered.connect(lambda *_: ran.append(1))
    f.run_item(r[0])
    QTest.mouseClick(f.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     f.list.visualItemRect(r[0]).center()); spin(4)
    chk(not ran and finder() is f, "C 눌러도 실행되지 않고 창은 그대로")
    f.edit.clear(); ime(f.edit, "2단")
    a = mw._cmds["view.split"]
    fired = []
    a.triggered.connect(lambda *_: fired.append(1))
    chk(cur(f) == "view.split", "C 2단 줄", str(cur(f)))
    a.setEnabled(False)
    QTest.keyClick(f.edit, Qt.Key.Key_Return); spin(8)
    chk(not fired, "C 연 뒤 꺼진 명령도 실행되지 않는다")
    a.setEnabled(True)
    if finder():
        finder().close(); spin(3)
    on0 = mw.bookmark_tree.btn_edit.isChecked()
    mw.bookmark_tree.btn_edit.setChecked(False); spin(6)
    f = open_finder()
    st = {c.cid: c.ok() for c in f.commands}
    chk(st["key:draw_pen_1"] is False and st["key:draw_pan"] is True, "C 보기 모드면 선 고르기는 흐림")
    f.close(); spin(3)
    mw.bookmark_tree.btn_edit.setChecked(on0); spin(4)

    # D
    f = open_finder()
    ime(f.edit, "ㅎㄱㅅㅈ")
    chk(cur(f) == "tools.settings", "D 초성으로 환경설정", str(cur(f)))
    f.edit.clear(); ime(f.edit, "환", pre=True)
    chk(0 < f.list.topLevelItemCount() < len(f.commands), "D 조합 중인 글자도 거른다", str(f.list.topLevelItemCount()))
    ime(f.edit, "")
    f.edit.clear(); QTest.keyClicks(f.edit, "pdf "); ime(f.edit, "병합")
    chk(cur(f) == "tools.merge", "D 낱말 여럿·대소문자 무시", str(cur(f)))
    f.edit.clear(); QTest.keyClicks(f.edit, "zzqq")
    chk(f.list.topLevelItemCount() == 0 and f.note.text(), "D 맞는 것이 없으면 안내")
    f.close(); spin(3)

    # B — 바꾼 키
    mw._prefs.setdefault("shortcuts", {})["goto_page"] = "Ctrl+Alt+G"
    mw._apply_shortcuts(mw._prefs["shortcuts"])
    f = open_finder()
    chk({c.cid: c.key for c in f.commands}["key:goto_page"] == "Ctrl+Alt+G", "B 사용자가 바꾼 키를 보인다")
    f.close(); spin(3)

    # E
    if hasattr(mw, "_set_photo_mode"):
        from viewer.photo_controller import PHOTO_OFF_CMDS
        mw._set_photo_mode(True); spin(12)
        f = open_finder()
        if f is None:
            mw.setFocus(); f = open_finder()
        st = {c.cid: c for c in f.commands}
        chk(not (set(PHOTO_OFF_CMDS) & set(st)) and not any(k.startswith("tools.sign>") for k in st), "E 사진 모드에서 뺀 명령은 없다")
        chk("key:save_as" not in st and st["key:add_bookmark"].ok() is False, "E 그 단축키도 따로 나오지 않고 PDF 전용은 흐림")
        f.close(); spin(3)
        mw._set_photo_mode(False); spin(8)
    # 모든 줄의 ok() 가 예외 없이
    f = open_finder() or None
    if f is not None:
        [c.ok() for c in f.commands]
        f.close()
    chk(not errs, "처리 안 된 예외 없음", "\n".join(errs[:3]))
except SystemExit:
    pass
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % e)
shutil.rmtree(root, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else "FAILED: %d" % len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
