# -*- coding: utf-8 -*-
"""261201-1(화면 디자인 SOT §2.9.2 '단추 툴팁의 키'): 단추에 단축키가 있으면 툴팁에 그 키를 키캡으로.

A. 탭 세부 줄·`모음` — 명령마다 기대 키(단축키 표 id)가 툴팁 키캡에 있다: 현재 파일 추가 Ctrl+D·다른 이름으로 저장 F12·인쇄 Ctrl+P·
   OCR Ctrl+Alt+O·환경설정 Ctrl+,·보기 탭 Ctrl+1~9·F5·새 창·폴더/파일 열기·저장·병합·종료. 키가 없는 명령(현재 폴더 추가 등)은 키캡이 없다.
   `인쇄` 툴팁에 메뉴 글의 `\\t` 키 칸이 새지 않는다.
B. 창 안 단추 — 본문 툴바 선 1~5·선 종류·지우개 둘·청소·되돌리기·다시실행·손바닥·크롭, 책갈피창 새로고침·저장·삭제(Del)·책갈피명 수정(F2),
   검색 줄 이전/다음 매치, 스크린샷 [클립보드로 복사]·[PDF 저장], 상태 막대 + 0 −, 사진 모드 토글(Alt+2), 본문 캡처(Ctrl+Shift+S).
C. 모든 단추를 돌아 — 기본 액션에 키가 있는 단추는 툴팁에 키캡, 어떤 툴팁에도 글로 쓴 키 '(Ctrl+…)'·'(F3)' 나 `\\t` 가 없다.
D. 단축키를 바꾸면 따라간다(Ctrl+D → Ctrl+Shift+D, 되돌리기 Ctrl+Z → Ctrl+Alt+Z).
종전 코드로 실패한다(현재 파일 추가·F12·OCR·환경설정·창 안 단추 대부분에 키가 없고, 인쇄 툴팁에 '\\t' 글).
"""
import os, sys, re, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QAbstractButton, QToolTip
from PyQt6.QtGui import QHelpEvent

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_keytips261201_%d" % os.getpid())     # 검사 작성 SOT §14.7.2 의 3
import modal_guard
modal_guard.install(label=lambda: "키 툴팁 261201", watch_ms=0, echo=False)       # §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


# 키캡 그림 대신 읽을 수 있는 표 — 그리는 함수는 그대로(모양은 test_shortcut_keys_261107)
from viewer.widgets import keycaps as _kc
_kc.keycap_html = lambda text, font, fg: "<img alt='KEY[%s]'>" % text
shown = []
QToolTip.showText = staticmethod(lambda *a, **k: shown.append(a[1] if len(a) > 1 else ""))


def tip(w):
    """툴팁 이벤트를 실제로 보내 뜬 글 — 앱이 가로채지 않으면 Qt 기본(단추의 toolTip)."""
    shown.clear()
    ev = QHelpEvent(QEvent.Type.ToolTip, QPoint(2, 2), w.mapToGlobal(QPoint(2, 2)))
    QApplication.sendEvent(w, ev)
    return shown[-1] if shown else w.toolTip()


def keys_in(t):
    return re.findall(r"KEY\[([^\]]*)\]", t or "")


root = Path(tempfile.mkdtemp(prefix="keytips261201_"))
try:
    folder = root / "f"; folder.mkdir()
    a = folder / "a.pdf"
    d = fitz.open()
    for i in range(3):
        d.new_page().insert_text((72, 400), "A P%d" % i)
    d.set_toc([[1, "one", 1]]); d.save(str(a)); d.close()
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1500, 950); mw.show(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)
    mw._on_bookmark_activated(str(a), 0); spin(1.0)
    K = mw._sc_key

    # A — 탭 명령
    rb = mw._ribbon
    rib = {}
    for key in list(rb._rows):
        for b in rb._rows[key].findChildren(QAbstractButton):
            act = b.defaultAction() if hasattr(b, "defaultAction") else None
            cid = act.property("cmd_id") if act is not None else None
            if cid:
                rib.setdefault(str(cid), []).append(b)
    want = {"fav.add_file": "fav_add_file", "file.save_as": "save_as", "file.print": "print", "tools.ocr": "ocr_read",
            "tools.settings": "settings", "file.new_window": "new_window", "file.open_folder": "open_folder",
            "file.open_file": "open_file", "file.save": "save", "tools.merge": "merge", "file.quit": "quit",
            "view.single": "view_single", "view.split": "toggle_split", "view.text": "view_text", "view.study": "view_study",
            "view.search": "view_search", "view.law": "view_law", "view.kipo": "view_kipo",
            "view.kcsc": "view_kcsc", "view.present": "present"}
    for cid, sid in want.items():
        bs = rib.get(cid) or []
        chk(bool(bs), "A 탭에 '%s' 단추가 있다" % cid)
        for b in bs:
            t = tip(b)
            chk(keys_in(t) == [K(sid)], "A '%s'(%s) 툴팁 키캡 = %s" % (b.text(), cid, K(sid)), repr(t[:120]))
            chk("\t" not in t, "A '%s' 툴팁에 '\\t' 글이 없다" % cid, repr(t[:80]))
    for cid in ("fav.add_folder", "fav.add_search", "fav.manage", "file.flatten", "file.export", "help.about",
                "view.shot"):                          # 261211-70: 캡처창은 기본 키 없음
        for b in rib.get(cid) or []:
            chk(keys_in(tip(b)) == [], "A 키가 없는 '%s' 에는 키캡이 없다" % cid, repr(tip(b)[:80]))

    # B — 창 안 단추
    mv, bt = mw.main_view, mw.bookmark_tree
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); spin(0.3)
    sp = mw.search_bar
    sp_prev = getattr(sp, "btn_prev", None)
    sp_next = getattr(sp, "btn_next", None)
    pairs = [(b, "draw_pen_%d" % (i + 1), "선 %d" % (i + 1)) for i, b in enumerate(mv._draw_pen_btns)]
    pairs += [(mv._draw_mode_btn, "draw_mode", "선 종류"), (mv._draw_erase_btns[0], "draw_erase_thin", "지우개(얇게)"),
              (mv._draw_erase_btns[1], "draw_erase_thick", "지우개(두껍게)"), (mv._draw_clear_btn, "draw_clear", "청소"),
              (mv._undo_btn, "edit_undo", "되돌리기"), (mv._redo_btn, "edit_redo", "다시실행"),
              (mv._draw_pan_btn, "draw_pan", "손바닥"), (mv.btn_crop, "crop", "크롭"),
              (bt.btn_refresh, "refresh", "책갈피 새로고침"), (bt.btn_save, "save", "책갈피창 저장"),
              (bt.btn_edit_single, "rename_item", "책갈피명 수정"),
              (sp_prev, "prev_match", "이전 매치"), (sp_next, "next_match", "다음 매치"),
              (getattr(mw, "btn_clip", None), "clipboard_save", "스크린샷 클립보드로 복사"),
              (getattr(mw, "btn_save_pdf", None), "save_shots_pdf", "스크린샷 PDF 저장"),
              (mw._photo_btn, "mode_photo", "사진 모드 토글(PDF 모드에서)")]
    pairs += [(b, sid, "상태 막대 " + n) for b, sid, n in zip(mw._zoom_btns, ("zoom_in", "zoom_reset", "zoom_out"), "+0−")]
    for b, sid, name in pairs:
        if b is None:
            chk(False, "B '%s' 단추를 찾는다" % name)
            continue
        t = tip(b)
        chk(keys_in(t) == [K(sid)], "B '%s' 툴팁 키캡 = %s" % (name, K(sid)), repr(t[:120]))
    t = tip(bt.btn_delete)
    chk(keys_in(t) == ["Del"], "B 책갈피창 '삭제' 툴팁 키캡 = Del", repr(t[:120]))
    cap = [b for b in mv.findChildren(QAbstractButton) if "캡처" in (b.toolTip() or "")]
    chk(bool(cap) and keys_in(tip(cap[0])) == [K("capture")], "B 본문 캡처 단추 툴팁 키캡 = %s(활성 창)" % K("capture"),
        repr(tip(cap[0])[:120]) if cap else "")
    t = tip(mw._zoom_btns[0])
    chk("포커스" in t and "KEY[" in t and t.index("KEY[") < t.index("포커스"), "B 여러 줄 툴팁은 첫 줄 끝에 키캡·설명은 아래", repr(t[:160]))
    chk(bool(mv._draw_pen_btns[0].toolTip()), "B 선 1 단추에 툴팁 글이 있다(종전 없음)", repr(mv._draw_pen_btns[0].toolTip()))

    # C — 모든 단추
    lit = re.compile(r"\((?:Ctrl|Alt|Shift|F\d)[^)]*\)")
    n_all = 0
    for b in mw.findChildren(QAbstractButton):
        t = tip(b)
        n_all += 1
        nm = (b.text() or b.toolTip() or type(b).__name__)[:24]
        chk(not lit.search(t), "C '%s' 툴팁에 글로 쓴 키가 없다" % nm, repr(t[:120]))
        chk("\t" not in t, "C '%s' 툴팁에 '\\t' 가 없다" % nm, repr(t[:80]))
        act = b.defaultAction() if hasattr(b, "defaultAction") else None
        if act is not None and (not act.shortcut().isEmpty() or "\t" in (act.text() or "")):
            chk(bool(keys_in(t)), "C 기본 액션에 키가 있는 '%s' 툴팁에 키캡" % nm, repr(t[:120]))
    print("  (단추 %d 개 돌았다)" % n_all)

    # D — 키를 바꾸면 따라간다
    mw._prefs.setdefault("shortcuts", {})["fav_add_file"] = "Ctrl+Shift+D"
    mw._prefs["shortcuts"]["edit_undo"] = "Ctrl+Alt+Z"
    mw._apply_shortcuts(mw._prefs["shortcuts"])
    chk(keys_in(tip(rib["fav.add_file"][0])) == [K("fav_add_file")] and "D" in K("fav_add_file") and "Shift" in K("fav_add_file"),
        "D 현재 파일 추가 — 바꾼 키(Ctrl+Shift+D)를 따라간다", repr(tip(rib["fav.add_file"][0])[:100]))
    chk(keys_in(tip(mv._undo_btn)) == [K("edit_undo")] and "Alt" in K("edit_undo"),
        "D 되돌리기 단추 — 바꾼 키(Ctrl+Alt+Z)를 따라간다", repr(tip(mv._undo_btn)[:100]))
    mw.close()
finally:
    import shutil
    shutil.rmtree(root, ignore_errors=True)

print("\nRESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # 창 정리 중 종료 깨짐을 피한다(다른 검사와 같은 끝)
