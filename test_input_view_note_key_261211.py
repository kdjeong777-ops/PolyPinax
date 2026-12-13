# -*- coding: utf-8 -*-
"""261211-70(입력 SOT §3.2.1·노트 SOT §5.1·스크린샷 SOT §5, 사용자 지시·정정): 보기 탭 `노트` Ctrl+3 · 텍스트·단어장·검색 하나씩 밀기 · 캡처창은 단추 그대로·키 없음.

A. 기본 단축키 — view_note Ctrl+3 · view_text Ctrl+4 · view_study Ctrl+5 · view_search Ctrl+6, view_shot 은 빈 키, 겹침 없음
B. 노트 끔 — 보기 탭 `노트` 단추가 숨고, 실제 Ctrl+3 은 아무 일도 하지 않는다(오른쪽 창·탭 그대로). 캡처창 단추는 그대로. 단축키 창에 '노트' 줄 없음
C. 노트 켬 — `노트` 단추가 `텍스트` 바로 왼쪽에 보이고, Ctrl+3 → 노트 탭 · Ctrl+4 → 텍스트 · Ctrl+6 → 검색. 단축키 창에 '노트 Ctrl+3' 줄
D. 다시 끄면 숨고 Ctrl+3 무반응, 다시 켜도 컨트롤러는 같은 것(배경 줄이 늘지 않는다)
E. 설정 판 20 옮기기 — 옛 기본값만 밀고 사용자 키는 그대로·빼앗지 않음·view_shot 옛 기본값만 빈 키·idempotent
F. 모음 기본값은 그대로(view.shot 있음, view.note 는 넣지 않음 — 사용자 정정 '모음 바꾸지 말 것')
G. 노트 끔에 Ctrl+3 을 다른 일에 줘도 그 키가 산다(꺼진 노트 키와 겹쳐 먹통이 되지 않는다), 감춘 줄의 저장 값은 [확인] 뒤에도 남는다
수정 전 코드: A·B·C·E·F 실패(view_note 없음·Ctrl+3 = 텍스트·판 19).
"""
import os, sys, time, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("view_note_key")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "보기 노트 키", echo=False)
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


CTL = Qt.KeyboardModifier.ControlModifier
rc = 1
try:
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); mw.activateWindow(); pump()
    tgt = mw.main_view.view if hasattr(mw.main_view, "view") else mw

    # ── A ──
    d = mw._sc_defs
    got = {s: (d.get(s) or (None, None))[1] for s in ("view_note", "view_text", "view_study", "view_search")}
    chk(got == {"view_note": "Ctrl+3", "view_text": "Ctrl+4", "view_study": "Ctrl+5", "view_search": "Ctrl+6"},
        "A1 기본 키 노트 3·텍스트 4·단어장 5·검색 6", str(got))
    chk((d.get("view_shot") or (None, None))[1] == "", "A2 캡처창 단축키 기본 없음(빈 키)", str(d.get("view_shot")))
    keys = [v[1].replace(" ", "").lower() for v in d.values() if v[1]]
    chk(len(keys) == len(set(keys)), "A3 기본 단축키끼리 겹치지 않는다", str(sorted(k for k in keys if keys.count(k) > 1)))

    # ── B 노트 끔 ──
    mw._apply_prefs({**mw._prefs, "notes": {"on": False}}); pump()
    va = mw._view_acts
    chk("note" in va and not va["note"].isVisible(), "B1 노트 끔 — 보기 탭 '노트' 숨김")
    chk("shot" in va and va["shot"].isVisible(), "B2 보기 탭 캡처창 단추는 그대로")
    mw._ribbon.select("view"); pump(0.1)
    row = mw._ribbon.row("view")
    texts = [a.iconText() for a in row.actions() if not a.isSeparator() and row.widgetForAction(a) is not None
             and row.widgetForAction(a).isVisibleTo(row)]
    chk("노트" not in texts and "캡처창" in texts, "B3 줄에 노트 단추는 안 보이고 캡처창은 보인다", str(texts))
    from viewer.widgets.settings_dialog import SettingsDialog
    dlg = SettingsDialog(dict(mw._prefs), mw, host=mw)
    dlg._ensure_page("shortcuts") if getattr(dlg, "sc_panel", None) is None else None
    chk("view_note" not in dlg.sc_panel._edits and "view_text" in dlg.sc_panel._edits, "B5 노트 끔 — 단축키 창에 '노트' 줄 없음")
    dlg.deleteLater()
    QTest.keyClick(tgt, Qt.Key.Key_1, CTL); pump(0.2)        # 1단 — 오른쪽 창 숨김
    s0 = (mw.act_toggle_search.isChecked(), mw.search_tabs.currentWidget())
    QTest.keyClick(tgt, Qt.Key.Key_3, CTL); pump(0.2)
    chk((mw.act_toggle_search.isChecked(), mw.search_tabs.currentWidget()) == s0 and not mw.act_toggle_search.isChecked(),
        "B4 노트 끔 — Ctrl+3 은 아무 일도 하지 않는다(종전: 텍스트를 열었다)")

    # ── C 노트 켬 ──
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    c1 = mw._notes_ctl
    chk(va["note"].isVisible(), "C1 노트 켬 — 보기 탭 '노트' 보임")
    texts = [a.iconText() for a in row.actions() if not a.isSeparator() and row.widgetForAction(a) is not None
             and row.widgetForAction(a).isVisibleTo(row)]
    chk("노트" in texts and "텍스트" in texts and texts.index("텍스트") == texts.index("노트") + 1,
        "C2 '노트' 가 '텍스트' 바로 왼쪽", str(texts))
    dlg = SettingsDialog(dict(mw._prefs), mw, host=mw)
    dlg._ensure_page("shortcuts") if getattr(dlg, "sc_panel", None) is None else None
    ed = dlg.sc_panel._edits.get("view_note")
    chk(ed is not None and ed.keySequence().toString() == "Ctrl+3", "C7 노트 켬 — 단축키 창에 '노트 Ctrl+3' 줄")
    dlg.deleteLater()
    QTest.keyClick(tgt, Qt.Key.Key_3, CTL); pump(0.3)
    chk(mw.act_toggle_search.isChecked() and c1 is not None and mw.search_tabs.currentWidget() is c1.pane,
        "C3 Ctrl+3 → 오른쪽 창·노트 탭")
    QTest.keyClick(tgt, Qt.Key.Key_4, CTL); pump(0.2)
    chk(mw.search_tabs.currentWidget() is mw.text_panel, "C4 Ctrl+4 → 텍스트")
    QTest.keyClick(tgt, Qt.Key.Key_6, CTL); pump(0.2)
    chk(mw.search_tabs.currentWidget() is mw.search_area, "C5 Ctrl+6 → 검색(종전 캡처창)")
    va["note"].trigger(); pump(0.2)
    chk(mw.search_tabs.currentWidget() is c1.pane, "C6 단추를 눌러도 노트 탭")

    # ── D 끄고 다시 켬 ──
    n_thr = sum(1 for t in threading.enumerate() if t.name == "notes")
    mw._apply_prefs({**mw._prefs, "notes": {"on": False}}); pump()
    chk(not va["note"].isVisible() and c1.pane is None, "D1 다시 끄면 단추 숨김·노트 탭 뺌")
    mw.search_tabs.setCurrentWidget(mw.text_panel); pump(0.1)
    QTest.keyClick(tgt, Qt.Key.Key_3, CTL); pump(0.2)
    chk(mw.search_tabs.currentWidget() is mw.text_panel, "D2 끈 뒤 Ctrl+3 무반응")
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    chk(mw._notes_ctl is c1 and c1.pane is not None and va["note"].isVisible(), "D3 다시 켜면 같은 컨트롤러·노트 탭")
    n_thr2 = sum(1 for t in threading.enumerate() if t.name == "notes")
    chk(n_thr2 <= max(n_thr, 1), "D4 끄고 켜도 노트 배경 줄이 늘지 않는다", "%d → %d" % (n_thr, n_thr2))

    # ── E 설정 판 20 ──
    from viewer import settings_store as ss
    chk(ss.CURRENT_SCHEMA >= 20, "E1 설정 판 20 이상", str(ss.CURRENT_SCHEMA))
    old = {"schema_version": 19, "preferences": {"shortcuts": {
        "view_text": "Ctrl+3", "view_study": "Ctrl+4", "view_search": "Ctrl+5", "view_shot": "Ctrl+6", "view_law": "Ctrl+7"}}}
    sc = ss._migrate(old)["preferences"]["shortcuts"]
    chk(sc.get("view_text") == "Ctrl+4" and sc.get("view_study") == "Ctrl+5" and sc.get("view_search") == "Ctrl+6"
        and sc.get("view_shot") == "" and sc.get("view_law") == "Ctrl+7" and sc.get("view_note", "Ctrl+3") == "Ctrl+3",
        "E2 옛 기본값은 하나씩 밀고 view_shot 옛 기본값은 빈 키", str(sc))
    sc7 = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": {"view_shot": "F7"}}})["preferences"]["shortcuts"]
    chk(sc7.get("view_shot") == "F7", "E7 사용자가 정한 캡처창 키는 그대로", str(sc7))
    mine = {"schema_version": 19, "preferences": {"shortcuts": {
        "view_text": "F9", "view_study": "Ctrl+4", "view_search": "Ctrl+5", "print": "Ctrl+6", "zoom_x": "Ctrl+3"}}}
    sc = ss._migrate(mine)["preferences"]["shortcuts"]
    # 261211-82 K31: 검색(Ctrl+5→6)이 사용자 키(print Ctrl+6)에 막혀 Ctrl+5 에 남으면 단어장(Ctrl+4→5)도 남는다 — 종전 기대(단어장 Ctrl+5)는 검색과 겹쳤다
    chk(sc["view_text"] == "F9" and sc["view_study"] == "Ctrl+4" and sc["view_search"] == "Ctrl+5" and sc["print"] == "Ctrl+6",
        "E3 바꾼 키는 그대로, 막힌 뒤 id 가 남으면 앞 id 도 남음(겹침 없음)", str(sc))
    chk(sc["view_search"] == "Ctrl+5" and sc["print"] == "Ctrl+6", "E4 새 키가 사용자 키면 빼앗지 않는다", str(sc))
    chk(sc.get("view_note") == "", "E5 Ctrl+3 을 사용자가 다른 일에 두었으면 노트 키는 빈 키", str(sc))
    again = ss._migrate({"schema_version": 19, "preferences": {"shortcuts": dict(sc)}})["preferences"]["shortcuts"]
    chk(again == sc, "E6 다시 돌려도 같다(idempotent)", str(again))

    # ── F 모음 ──
    from viewer.widgets.ribbon import DEFAULT_COLLECTION
    chk("view.shot" in DEFAULT_COLLECTION and "view.note" not in DEFAULT_COLLECTION,
        "F1 모음 기본값은 그대로(캡처창 있음 — 노트는 사용자가 모음 관리에서 넣는다)")

    # ── G 노트 끔에 Ctrl+3 을 다른 일에 ──
    mw._apply_prefs({**mw._prefs, "notes": {"on": False}}); pump()
    sc_now = dict(mw._prefs.get("shortcuts") or {})
    sc_now.update({"view_text": "Ctrl+3", "view_note": "Ctrl+3"})      # 노트 줄은 감춰져 있어 사용자가 텍스트에 Ctrl+3 을 줌
    mw._prefs["shortcuts"] = sc_now
    mw._apply_shortcuts(sc_now); mw._note_key_enable(); pump(0.1)
    QTest.keyClick(tgt, Qt.Key.Key_1, CTL); pump(0.2)
    QTest.keyClick(tgt, Qt.Key.Key_3, CTL); pump(0.2)
    chk(mw.act_toggle_search.isChecked() and mw.search_tabs.currentWidget() is mw.text_panel,
        "G1 노트 끔 — 다른 일에 준 Ctrl+3 이 산다(겹쳐 먹통 아님)")
    dlg = SettingsDialog(dict(mw._prefs, shortcuts={"view_note": "F8", "view_text": "Ctrl+4"}), mw, host=mw)
    dlg._ensure_page("shortcuts") if getattr(dlg, "sc_panel", None) is None else None
    out = dlg.result_prefs().get("shortcuts") or {}
    chk(dlg._sc_hidden == ("view_note",) and out.get("view_note") == "F8", "G2 감춘 노트 줄의 저장 값은 그대로", str(out.get("view_note")))
    dlg.deleteLater()
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
