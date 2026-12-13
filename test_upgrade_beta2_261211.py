# -*- coding: utf-8 -*-
"""261211-80(릴리스 SOT §2.4·§9 U5, 사용자 지시 '업그레이드시 회귀 등의 문제가 없게'): 1.1.1·1.1.2-beta.1 의 설정을 시드하고 새 코드로 연다.

단축키 창 [확인] 을 한 번이라도 누른 사용자는 settings.json 에 **모든 id 의 키**가 저장된다(`ShortcutsPanel.result_shortcuts`) —
그 판의 기본값이 그대로 박힌 지도를 새 판이 읽는다. 아래 OLD_* 는 각 태그의 `MainWindow._sc_defs` 기본 키(태그 소스에서 뽑음).

A. 지도 셋(1.1.1 판 15 · beta.1 판 19 · 키를 한 번도 안 바꿈) — 옮긴 뒤 실제 키(사용자 값 ∪ 새 기본값)에 겹침이 없고,
   노트 Ctrl+3·텍스트 4·단어장 5·검색 6·캡처창 빈 키·파일 열기 Ctrl+O·폴더 열기 Ctrl+Shift+O·파일 닫기 Ctrl+W
B. 사용자가 바꾼 키는 그대로 — 텍스트를 F9 로 둔 사용자, Ctrl+3 을 인쇄에 둔 사용자(노트 키는 빈 키), 캡처창을 F7 로 둔 사용자
C. 실제 길 — beta.1 지도로 settings.json(판 19)을 시험 폴더에 쓰고 MainWindow 를 만든다:
   C1 실제 단축키 객체에 같은 키 둘 없음 · C2 노트 끔(기본) — 노트 컨트롤러 없음·notes.db·note_styles.json 을 만들지 않음 ·
   C3 옮기기 전 사본 settings.v19.bak.json · C4 저장하면 판 20·단축키 옮긴 값·노트 끔이 파일에 · C5 옛 키(즐겨찾기·최근 폴더)는 그대로
D. 되돌림(새 판 파일을 옛 판이 읽음)의 다음 단계 — beta.1 앱이 판 19 로 다시 쓴 파일(노트 칸 없음·옮긴 단축키 그대로)을 새 판이 다시 읽어도
   단축키가 또 밀리지 않는다(텍스트 Ctrl+4 그대로·겹침 없음)
"""
import os, sys, json, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("upgrade_beta2")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QKeySequence

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "업그레이드 beta.2", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(t=0.3):
    end = time.monotonic() + t
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


OLD_111 = {"new_window": "Ctrl+N", "open_folder": "Ctrl+O", "open_file": "Ctrl+Shift+O", "refresh": "Ctrl+R", "save": "Ctrl+S",
           "save_as": "F12", "copy_path": "Ctrl+Shift+C", "new_folder": "Ctrl+Shift+N", "reveal": "Alt+Shift+R", "info": "Alt+Enter",
           "print": "Ctrl+P", "merge": "Ctrl+M", "search_focus": "Ctrl+F", "next_match": "F3", "prev_match": "Shift+F3",
           "rename_item": "F2", "bm_expand_all": "Ctrl+Shift+]", "bm_collapse_all": "Ctrl+Shift+[", "view_single": "Ctrl+1",
           "toggle_split": "Ctrl+2", "view_text": "Ctrl+3", "view_study": "Ctrl+4", "view_search": "Ctrl+5", "view_shot": "Ctrl+6",
           "view_law": "Ctrl+7", "view_kipo": "Ctrl+8", "view_kcsc": "Ctrl+9", "present": "F5", "zoom_in": "Ctrl++",
           "zoom_out": "Ctrl+-", "zoom_reset": "Ctrl+0", "rotate_left": "Ctrl+[", "rotate_right": "Ctrl+]", "mode_pdf": "Alt+1",
           "mode_photo": "Alt+2", "crop": "Ctrl+Shift+X", "new_page": "Ctrl+Enter", "add_bookmark": "Ctrl+B", "hyperlink": "Ctrl+K",
           "ocr_read": "Ctrl+Alt+O", "settings": "Ctrl+,", "capture": "Ctrl+Shift+S", "save_shots_pdf": "Ctrl+Alt+S",
           "clipboard_save": "Ctrl+Alt+C", "draw_pen_1": "Ctrl+Shift+1", "draw_pen_2": "Ctrl+Shift+2", "draw_pen_3": "Ctrl+Shift+3",
           "draw_pen_4": "Ctrl+Shift+4", "draw_pen_5": "Ctrl+Shift+5", "draw_clear": "Ctrl+Shift+Backspace", "edit_undo": "Ctrl+Z",
           "edit_redo": "Ctrl+Y", "quit": "Ctrl+Q"}
OLD_B1 = dict(OLD_111, open_folder="Ctrl+Shift+O", open_file="Ctrl+O", close_file="Ctrl+W", goto_page="Ctrl+G",
              text_highlight="Ctrl+Alt+H")
WANT = {"view_note": "Ctrl+3", "view_text": "Ctrl+4", "view_study": "Ctrl+5", "view_search": "Ctrl+6", "view_shot": "",
        "open_file": "Ctrl+O", "open_folder": "Ctrl+Shift+O", "close_file": "Ctrl+W"}


def norm(k):
    return QKeySequence(k or "").toString().replace(" ", "").lower()


def effective(defs, sc):
    return {sid: (sc.get(sid, meta[1]) if isinstance(sc, dict) else meta[1]) for sid, meta in defs.items()}


def dupes(eff):
    seen = {}
    for sid, k in eff.items():
        if k:
            seen.setdefault(norm(k), []).append(sid)
    return {k: v for k, v in seen.items() if len(v) > 1}


rc = 1
try:
    from viewer import settings_store as ss
    from viewer.app import MainWindow
    from viewer.notes import store as nstore
    from viewer.notes import styles as nstyles

    # ── C 실제 길(먼저 — 설정 파일이 없을 때 MainWindow 가 첫 실행 기본값을 쓰지 않게) ──
    sp = ss.settings_path("settings.json")
    sp.parent.mkdir(parents=True, exist_ok=True)
    for f in sp.parent.glob("settings*.json"):
        f.unlink()
    if nstore.db_path().exists():
        nstore.db_path().unlink()
    fav = str(sp.parent / "즐겨찾는 폴더")
    seed = {"schema_version": 19, "recent_folders": [fav], "favorites": [{"path": fav, "name": "업무"}],
            "render_dpi": 192, "fit_mode": "page", "preferences": {"shortcuts": dict(OLD_B1)}}
    sp.write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); pump(0.6)
    seqs = {}
    for sid, (kind, obj) in mw._sc_objs.items():
        ks = [obj.shortcut()] if kind == "action" else list(obj.keys())
        for k in ks:
            if not k.isEmpty():
                seqs.setdefault(k.toString().lower(), []).append(sid)
    dup = {k: v for k, v in seqs.items() if len(v) > 1}
    chk(not dup, "C1 실제 단축키 객체에 같은 키 둘 없음", str(dup))
    real = {sid: mw._sc_objs[sid][1].keys()[0].toString() if mw._sc_objs[sid][0] == "shortcut" and mw._sc_objs[sid][1].keys()
            else (mw._sc_objs[sid][1].shortcut().toString() if mw._sc_objs[sid][0] == "action" else "") for sid in WANT}
    chk(real == WANT, "C1b 실제 키 노트 3·텍스트 4·단어장 5·검색 6·캡처창 없음·Ctrl+O 파일·Ctrl+W 닫기", str(real))
    chk(getattr(mw, "_notes_ctl", None) is None, "C2 노트 끔(기본) — 노트 컨트롤러 없음")
    chk(not nstore.db_path().exists(), "C2b 노트 끔 — notes.db 를 만들지 않는다", str(nstore.db_path()))
    chk(not ss.settings_path(nstyles.STYLE_FILE).exists(), "C2c 노트 끔 — note_styles.json 을 만들지 않는다")
    chk(sp.with_name("settings.v19.bak.json").exists(), "C3 옮기기 전 사본 settings.v19.bak.json")
    mw._save_settings_now()
    from viewer import bg_write
    bg_write.flush()
    saved = json.loads(sp.read_text(encoding="utf-8"))
    ssc = (saved.get("preferences") or {}).get("shortcuts") or {}
    chk(saved.get("schema_version") == ss.CURRENT_SCHEMA == 20, "C4 저장하면 판 20", str(saved.get("schema_version")))
    chk(ssc.get("view_text") == "Ctrl+4" and ssc.get("view_shot") == "" and ssc.get("view_search") == "Ctrl+6",
        "C4b 파일에 옮긴 단축키", str({k: ssc.get(k) for k in WANT}))
    chk(not ((saved.get("preferences") or {}).get("notes") or {}).get("on"), "C4c 파일에도 노트 끔(칸이 없거나 on 거짓)",
        str((saved.get("preferences") or {}).get("notes")))
    chk(fav in (saved.get("recent_folders") or []) and any(f.get("path") == fav for f in (saved.get("favorites") or [])),
        "C5 최근 폴더·즐겨찾기 그대로")
    mw.close(); pump(0.2)

    defs = mw._sc_defs
    # ── A 지도 셋 ──
    for name, ver, sc in (("1.1.1", 15, dict(OLD_111)), ("beta.1", 19, dict(OLD_B1)), ("안 바꿈", 19, None)):
        d = {"schema_version": ver, "preferences": ({"shortcuts": sc} if sc is not None else {})}
        out = (ss._migrate(json.loads(json.dumps(d))).get("preferences") or {}).get("shortcuts")
        eff = effective(defs, out)
        chk(not dupes(eff), "A %s — 옮긴 뒤 겹침 없음" % name, str(dupes(eff)))
        got = {k: eff.get(k) for k in WANT}
        chk(got == WANT, "A %s — 노트 3·텍스트 4·단어장 5·검색 6·캡처창 없음·열기·닫기" % name, str(got))

    # ── B 사용자 키 ──
    sc = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": dict(OLD_B1, view_text="F9")}})["preferences"]["shortcuts"]
    eff = effective(defs, sc)
    chk(eff["view_text"] == "F9" and eff["view_note"] == "Ctrl+3" and not dupes(eff), "B1 텍스트 F9 는 그대로·노트 Ctrl+3", str(dupes(eff)))
    sc = ss._migrate({"schema_version": 15, "preferences": {"shortcuts": dict(OLD_111, print="Ctrl+3", view_text="F9")}})["preferences"]["shortcuts"]
    eff = effective(defs, sc)
    chk(eff["print"] == "Ctrl+3" and eff["view_note"] == "" and not dupes(eff), "B2 Ctrl+3 을 인쇄에 둔 사용자 — 노트 키는 빈 키", str(dupes(eff)))
    sc = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": dict(OLD_B1, view_shot="F7")}})["preferences"]["shortcuts"]
    eff = effective(defs, sc)
    chk(eff["view_shot"] == "F7" and not dupes(eff), "B3 캡처창 F7 은 그대로", str(dupes(eff)))

    # ── D 되돌렸다 다시 올림 ──
    after = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": dict(OLD_B1)}})
    back = {"schema_version": 19, "preferences": {"shortcuts": dict(after["preferences"]["shortcuts"])}}   # beta.1 이 판 19 로 다시 씀(노트 칸 없음)
    again = ss._migrate(json.loads(json.dumps(back)))["preferences"]["shortcuts"]
    eff = effective(defs, again)
    chk(eff["view_text"] == "Ctrl+4" and eff["view_study"] == "Ctrl+5" and eff["view_search"] == "Ctrl+6" and not dupes(eff),
        "D1 되돌렸다 다시 올려도 또 밀리지 않는다", str({k: eff.get(k) for k in WANT}))
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
