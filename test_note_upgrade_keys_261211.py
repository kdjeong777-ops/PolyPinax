# -*- coding: utf-8 -*-
"""261211-82(입력 SOT §3.2.1·노트 SOT §3.5·§5.1, 점검 261211-80 K31~K34, 사용자 지시 '업그레이드시 회귀 등의 문제가 없게').

K31 설정 옮기기(옛 판 설정 시드 — beta.1 판 19·1.1.1 판 17)에서 사용자 키에 막힌 뒤 id 가 남으면 앞 id 도 남는다(겹침 없음)
K32 단축키 창 [확인] 은 기본 키가 없는 id(view_shot)의 지운 키도 "" 로 남긴다
K33 노트를 다시 켤 때 view_note 키가 다른 일에 쓰이면 빈 키로 저장하고 상태 줄 알림(실제 MainWindow, 환경설정 적용 길)
K34 note_styles.json·polynote.json — 더 새 판의 파일은 덮지 않는다
덧. 다른 문서로 옮긴 뒤 앞 노트 저장이 실패하면 쓴 글을 notes\\unsaved 에 남기고 알린다(실제 문서 바꿈)
수정 전 코드: 모두 실패. 시험 설정 폴더.
"""
import os, sys, time, json, shutil, tempfile, copy
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_upgrade_keys_82")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 업그레이드 키", echo=False)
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


def dupes(sc):
    seen, out = {}, []
    for k, v in sc.items():
        if not v:
            continue
        n = v.replace(" ", "").lower()
        if n in seen:
            out.append((seen[n], k, v))
        seen[n] = k
    return out


rc = 1
try:
    from viewer import settings_store as ss
    BETA1 = {"view_single": "Ctrl+1", "toggle_split": "Ctrl+2", "view_text": "Ctrl+3", "view_study": "Ctrl+4",
             "view_search": "Ctrl+5", "view_shot": "Ctrl+6", "open_file": "Ctrl+O", "open_folder": "Ctrl+Shift+O"}

    # ── K31 ──
    try:
        for other_key, label in (("Ctrl+6", "다른 id 에 Ctrl+6"), ("Ctrl+5", "다른 id 에 Ctrl+5"), ("Ctrl+4", "다른 id 에 Ctrl+4")):
            sc = dict(BETA1, goto_page=other_key)
            d = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": sc}})
            out = d["preferences"]["shortcuts"]
            chk(not dupes(out) and out["goto_page"] == other_key, "K31 beta.1(판 19) + %s → 겹침 없음·사용자 키 그대로" % label,
                str(dupes(out)) + " " + str({k: out.get(k) for k in ("view_note", "view_text", "view_study", "view_search", "goto_page")}))
        sc = {"open_folder": "Ctrl+O", "open_file": "Ctrl+Shift+O", "goto_page": "Ctrl+O",
              "view_text": "Ctrl+3", "view_study": "Ctrl+4", "view_search": "Ctrl+5", "view_shot": "Ctrl+6"}
        d = ss._migrate({"schema_version": 17, "preferences": {"shortcuts": sc}})
        out = d["preferences"]["shortcuts"]
        new_d = [x for x in dupes(out) if x[2].replace(" ", "").lower() != "ctrl+o"]     # 시드에 처음부터 있던 Ctrl+O 둘은 옮기기 탓이 아니다
        chk(out["open_file"] != out["open_folder"] and not new_d, "K31 1.1.1(판 17, v18 열기 키 맞바꿈) + 다른 id 에 Ctrl+O → 옮기기가 새 겹침을 만들지 않음",
            str({k: out.get(k) for k in ("open_file", "open_folder", "goto_page")}))
        d = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": dict(BETA1)}})
        out = d["preferences"]["shortcuts"]
        chk(out["view_text"] == "Ctrl+4" and out["view_study"] == "Ctrl+5" and out["view_search"] == "Ctrl+6" and out["view_shot"] == ""
            and out.get("view_note", "Ctrl+3") == "Ctrl+3", "K31 기본 경로(옛 기본값 그대로)는 종전대로 옮김", str(out))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K31 예외")

    # ── K32 ──
    try:
        from collections import OrderedDict
        from viewer.widgets.shortcuts_dialog import ShortcutsPanel
        defs = OrderedDict([("view_search", ("검색", "Ctrl+6", "보기")), ("view_shot", ("캡처창", "", "보기"))])
        p = ShortcutsPanel(defs, {"view_shot": "Ctrl+9"})
        from PyQt6.QtGui import QKeySequence
        p._edits["view_shot"].setKeySequence(QKeySequence())
        r = p.result_shortcuts()
        chk(r.get("view_shot", None) == "", "K32 기본 키 없는 id 의 지운 키도 \"\" 로 저장", str(r))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K32 예외")

    # ── K34 ──
    try:
        from viewer.notes import styles
        from viewer.notes import standalone
        sp = ss.settings_path(styles.STYLE_FILE)
        sp.parent.mkdir(parents=True, exist_ok=True)
        newer = json.dumps({"v": 99, "styles": {"h1": {"size_pt": 30}}, "future": 1})
        sp.write_text(newer, encoding="utf-8")
        styles.save_stored({"h1": {"size_pt": 20}})
        zp = ss.settings_path(standalone.ZOOM_FILE)
        zn = json.dumps({"v": 99, "full_zoom": 2.0, "future": 1})
        zp.write_text(zn, encoding="utf-8")
        standalone.save_full_zoom(1.5)
        time.sleep(0.6); pump(timeout=0.3)
        chk(sp.read_text(encoding="utf-8") == newer, "K34 note_styles.json — 더 새 판 파일을 덮지 않음")
        chk(zp.read_text(encoding="utf-8") == zn, "K34 polynote.json — 더 새 판 파일을 덮지 않음")
        sp.unlink(); zp.unlink()
        styles.save_stored({"h1": {"size_pt": 20}}); time.sleep(0.5)
        chk(sp.exists() and json.loads(sp.read_text(encoding="utf-8"))["styles"]["h1"]["size_pt"] == 20, "K34 같은 판·없는 파일은 종전대로 씀")
        sp.unlink()
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K34 예외")

    # ── K33·덧 (실제 창) ──
    try:
        from viewer.app import MainWindow
        mw = MainWindow()
        mw._skip_save_on_close = True
        mw.resize(1300, 850); mw.show(); pump()
        shown = []
        _sm = mw.status.showMessage
        mw.status.showMessage = lambda text, ms=0: (shown.append(str(text)), _sm(text, ms))[1]
        sc = dict(mw._prefs.get("shortcuts") or {})
        sc["goto_page"] = "Ctrl+3"                       # 노트 끔 동안 Ctrl+3 을 다른 일에
        mw._apply_prefs({**mw._prefs, "notes": {"on": False}, "shortcuts": sc}); pump()
        mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
        cur = (mw._prefs.get("shortcuts") or {})
        chk(cur.get("view_note") == "" and cur.get("goto_page") == "Ctrl+3", "K33 노트를 켤 때 겹치는 view_note 는 빈 키로 저장", str({k: cur.get(k) for k in ("view_note", "goto_page")}))
        chk(any("노트 단축키" in s for s in shown), "K33 상태 줄 알림", str(shown[-3:]))
        # 덧 — 다른 문서로 옮긴 뒤 앞 노트 저장 실패
        tmp = Path(tempfile.mkdtemp(prefix="note82_"))
        a, b = tmp / "first82.pdf", tmp / "second82.pdf"
        shutil.copy(fx.text_pdf(), a); shutil.copy(fx.text_pdf(), b)
        ctl = mw._notes_ctl
        mw.open_pdf(a); fx.wait_main_open(mw)
        mw.act_toggle_search.setChecked(True)
        mw.search_tabs.setCurrentWidget(ctl.pane); pump()
        ctl.doc_changed()
        pump(lambda: ctl._loaded_for == str(a) and not ctl.pane.editor.isReadOnly(), 8)
        ctl.pane.editor.setPlainText("lost words 82")
        ctl._dirty = True
        from viewer.notes.store import NotesStore, notes_dir
        ud = notes_dir() / "unsaved"
        before = set(ud.glob("*.html")) if ud.exists() else set()
        _sn = NotesStore.save_note

        def locked(*x, **k):
            import sqlite3
            time.sleep(0.2)
            raise sqlite3.OperationalError("database is locked")
        NotesStore.save_note = locked
        try:
            mw.open_pdf(b); fx.wait_main_open(mw)
            ctl.doc_changed()
            pump(lambda: ud.exists() and set(ud.glob("first82*.html")) - before and "first82.pdf" in ctl.pane.lbl_notice.text(), 10)
        finally:
            NotesStore.save_note = _sn
        new = sorted(set(ud.glob("first82*.html")) - before) if ud.exists() else []
        chk(bool(new) and "lost words 82" in new[0].read_text(encoding="utf-8"), "덧1 앞 노트 글이 notes\\unsaved 에 남음", str(new))
        chk("first82.pdf" in ctl.pane.lbl_notice.text() and not ctl.pane.lbl_notice.isHidden(), "덧2 노트창 알림 줄(남는 알림)에 알림", repr(ctl.pane.lbl_notice.text()))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K33·덧 예외")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
