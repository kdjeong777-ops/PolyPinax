# -*- coding: utf-8 -*-
"""261211-78(노트 SOT §5.3·§8.1, 디자인 SOT §2.5 '태그 칩', 사용자 지시): 노트창이 한 일은 창 왼쪽 아래 상태 줄 · 다크에서 자동 태그 칩 대비.

실제 `MainWindow`(노트 켬)·`NotesController`·PolyNote `NoteAppWindow` 를 오프스크린으로, 시험 설정 폴더.
A. 태그 더하기·[다시 채우기]·저장 결과가 본 창 상태 줄에(노트창 알림 줄은 비어 있음) — 저장 실패는 상태 줄 + 알림 줄에도 남는다
B. PolyNote 는 그 창의 상태 줄에
C. 자동 태그 칩 — 라이트·다크 모두 디자인 SOT '태그 칩' 토큰(글자·바탕 대비 4.5 이상), 테마를 바꾸면 칩도 바뀐다(옛 꼴에 머물지 않음).
   서지 상태 줄·태그 입력 칸 안내 글은 앱 팔레트의 안내 글자 토큰
수정 전 코드: A·B·C 실패(상태 줄에 아무것도 없음·칩은 palette(mid) 로 테마를 바꿔도 옛 꼴).
"""
import os, sys, time, shutil, tempfile, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_status_78")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPalette, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 상태 줄·다크", echo=False)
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


def lum(c):
    c = QColor(c)
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def css(ss, key):
    m = re.search(r"QToolButton\{[^}]*?(?<![-\w])%s:\s*(#[0-9a-fA-F]{3,6})" % key, ss)
    return m.group(1) if m else ""


tmp = Path(tempfile.mkdtemp(prefix="note78_"))
pdf = tmp / "doc78.pdf"
shutil.copy(fx.text_pdf(), pdf)
rc = 1
try:
    from viewer.app import MainWindow
    from viewer.notes import cite
    from viewer.notes.store import NotesStore
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); pump()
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
    mw.status.showMessage = lambda text, ms=0: (shown.append(str(text)), _sm(text, ms))[1]   # 다른 알림(자동 태그 등)이 곧 덮을 수 있어 받아 적는다

    # ── A ──
    try:
        mw.status.clearMessage()
        pane.tags.inp.setText("alpha78")
        pane.tags.inp.returnPressed.emit(); pump(timeout=0.3)
        chk(any("#alpha78" in s for s in shown) and pane.lbl_notice.isHidden(), "A1 태그 더하기 → 상태 줄(알림 줄은 비어 있음)", repr(shown[-3:]))
        _bc = cite.build_csl
        cite.build_csl = lambda path, online=False, opener=None: {"type": "article-journal", "title": "Refilled 78"}
        try:
            mw.status.clearMessage()
            ctl.refill_apa()
            pump(lambda: any("서지" in s for s in shown), 5)
        finally:
            cite.build_csl = _bc
        chk(any("다시 채웠습니다" in s for s in shown), "A2 [다시 채우기] → 상태 줄", repr(shown[-3:]))
        mw.status.clearMessage()
        pane.editor.setPlainText("note body 78")
        ctl._dirty = True; ctl.save_now(); ctl.queue.flush()
        pump(lambda: "저장했습니다" in mw.status.currentMessage(), 5)
        chk("저장했습니다" in mw.status.currentMessage() and pane.lbl_notice.isHidden(), "A3 저장 → 상태 줄", repr(mw.status.currentMessage()))
        _sn = NotesStore.save_note

        def locked(*a, **k):
            import sqlite3
            raise sqlite3.OperationalError("database is locked")
        NotesStore.save_note = locked
        try:
            pane.editor.setPlainText("note body 78 again")
            ctl._dirty = True; ctl.save_now(); ctl.queue.flush()
            pump(lambda: not pane.lbl_notice.isHidden(), 5)
        finally:
            NotesStore.save_note = _sn
        chk("저장하지 못했습니다" in mw.status.currentMessage() and "저장하지 못했습니다" in pane.lbl_notice.text(),
            "A4 저장 실패 — 상태 줄 + 노트창 알림 줄에도 남음", repr((mw.status.currentMessage(), pane.lbl_notice.text())))
        ctl.save_now(); ctl.queue.flush(); pump(timeout=0.3)
    except Exception:
        import traceback; traceback.print_exc(); fails.append("A 예외")

    # ── B ──
    win = None
    try:
        from viewer.notes import standalone
        win = standalone.NoteAppWindow()
        win.show(); pump(timeout=0.3)
        win.ctl.pane.notice("probe 78 done")
        chk(getattr(win, "status", None) is not None and win.status.currentMessage() == "probe 78 done",
            "B1 PolyNote — 그 창의 상태 줄", repr(getattr(getattr(win, "status", None), "currentMessage", lambda: None)()))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("B 예외")
    finally:
        if win is not None:
            win.close()

    # ── C ──
    try:
        from viewer import theme

        class TS:
            def get_manual(self, p): return ["mine78"]
            def get_auto(self, p): return ["2024", "en", "paper"]
            def get(self, p): return ["mine78", "2024", "en", "paper"]
        from viewer.notes.pane import NotePane
        theme.apply_app("light"); pump(timeout=0.2)
        p2 = NotePane(tag_store_fn=lambda: TS())
        p2.resize(420, 600); p2.show()
        p2.tags.set_path("x.pdf"); pump(timeout=0.2)
        for mode in ("light", "dark", "light"):
            theme.apply_app(mode); pump(timeout=0.3)
            autos = [c for c in p2.tags._chips if c.objectName() == "note_chip_auto"]
            ok = bool(autos)
            vals = []
            for c in autos:
                fg, bg = css(c.styleSheet(), "color"), css(c.styleSheet(), "background")
                im = c.grab().toImage()
                seen = {im.pixelColor(x, y).name() for x in range(im.width()) for y in range(im.height())}
                r = contrast(fg, bg) if fg and bg else 0
                vals.append((fg, bg, round(r, 2), bg.lower() in seen))
                ok = ok and r >= 4.5 and bg.lower() in seen
            dark_bg = all(lum(v[1]) < 0.2 for v in vals) if vals else False
            ok = ok and (dark_bg if mode == "dark" else not dark_bg)
            chk(ok, "C1 %s — 자동 태그 칩 토큰·대비 4.5 이상·그려진 바탕이 그 테마" % mode, str(vals))
            pal = QApplication.palette()
            ph = pal.color(QPalette.ColorRole.PlaceholderText).name()
            st = p2.apa.lbl_state.styleSheet()
            chk(ph in st and p2.tags.inp.palette().color(QPalette.ColorRole.PlaceholderText).name() == ph,
                "C2 %s — 서지 상태 줄·태그 칸 안내 글은 안내 글자 토큰(%s)" % (mode, ph), repr(st))
            print("   (%s) 안내 글 대비 %.2f" % (mode, contrast(ph, p2.tags.inp.palette().color(QPalette.ColorRole.Base))))
        theme.apply_app("light")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("C 예외")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
