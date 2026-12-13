# -*- coding: utf-8 -*-
"""노트 P2 — 해시태그 줄·프로젝트(261211-57, 노트 SOT §8·§15.3 test_note_tags_projects).

실제 MainWindow·실제 키 입력(오프스크린, 시험 설정 폴더).
A. 태그 칸에 '#' 없이·쉼표로 여럿 → 그 PDF 의 수동 태그(`TagStore` 한 길, 정규화·중복 제거)·file_tags.json 에 써짐
B. 칩 [×] — 수동 태그는 빠지고, 자동 태그(회색)는 '빼기'(rejected)로 다시 붙지 않음, 책갈피창 태그 표시 갱신
C. 프로젝트 — 새 프로젝트(본문 없어도 노트를 만들고 고름)·여러 개 고르기·칩으로 빼기·다른 PDF 의 노트는 따로
D. 프로젝트 지우기 — 확인 창에 연결된 노트 수, 지우면 노트는 남고 연결만 끊김
E. 메인 스레드는 notes.db 를 열지 않음
"""
import os, sys, time, shutil, tempfile, json, threading, traceback, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_tags")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 태그·프로젝트", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


_main_db = []
_orig_connect = sqlite3.connect
_ME = os.path.basename(__file__)


def _spy_connect(*a, **k):
    if threading.current_thread() is threading.main_thread() and "notes.db" in str(a[:1]):
        st = traceback.extract_stack()[:-1]
        for fr in reversed(st):
            b = os.path.basename(fr.filename)
            if b in ("dbutil.py", "store.py"):
                continue
            if b != _ME:
                _main_db.append("".join(traceback.format_list(st[-6:])))
            break
    return _orig_connect(*a, **k)


sqlite3.connect = _spy_connect

tmp = Path(tempfile.mkdtemp(prefix="note_tags_"))
src = Path(fx.text_pdf())
pa, pb = tmp / "ta.pdf", tmp / "tb.pdf"
shutil.copy(src, pa)
shutil.copy(src, pb)
import fitz
d = fitz.open(str(pb)); d.set_metadata({"title": "other"}); d.saveIncr(); d.close()

from viewer.app import MainWindow
from viewer import bg_write
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1400, 900)
mw.show()


def note_of(p):
    from viewer.notes.store import NotesStore, db_path
    if not db_path().exists():
        return None, []
    s = NotesStore(create=False)
    try:
        dd = s.find_doc(str(p))
        n = s.note_for_doc(dd["doc_id"]) if dd else None
        names = {x["project_id"]: x["name"] for x in s.list_projects()}
        return n, sorted(names.get(i, "?") for i in s.note_projects((n or {}).get("note_id")))
    finally:
        s.close()


try:
    mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}})
    c = mw._notes_ctl
    mw.search_tabs.setCurrentWidget(c.pane)
    pump(lambda: c.pane.lbl_name.text() == "ta.pdf" and not c.pane.editor.isReadOnly(), 8)
    store = mw.bookmark_tree._tags
    row = c.pane.tags
    refreshed = []
    _orig_refresh = mw.bookmark_tree.refresh_tag_labels
    mw.bookmark_tree.refresh_tag_labels = lambda paths=None: (refreshed.append(paths), _orig_refresh(paths))[1]

    # ── A ──
    row.inp.setFocus()
    from PyQt6.QtGui import QInputMethodEvent
    ev = QInputMethodEvent(); ev.setCommitString("연구 방법, ")   # 한글은 입력기 이벤트로(검사 작성 SOT §14.7.2 함정 24)
    QApplication.sendEvent(row.inp, ev)
    QTest.keyClicks(row.inp, "#Asphalt,asphalt")
    QTest.keyClick(row.inp, Qt.Key.Key_Return)
    man = store.get_manual(str(pa))
    chk(man == ["연구", "방법", "Asphalt"] or man == ["연구 방법", "Asphalt"], "A. '#' 없이·쉼표 — 정규화·중복 제거된 수동 태그", str(man))
    chk([x.text().split("  ")[0] for x in row._chips if x.objectName() == "note_chip"] == ["#" + m for m in man],
        "A. 수동 태그는 칩으로(자동 태그는 회색 칩으로 따로)", str([x.text() for x in row._chips]))
    bg_write.flush() if hasattr(bg_write, "flush") else pump(timeout=1.0)
    pump(timeout=0.5)
    raw = json.loads(Path(store._path).read_text(encoding="utf-8"))
    rec = next((v for k, v in raw.items() if k != "_meta" and k.lower().endswith("ta.pdf")), None)
    chk(rec is not None and "Asphalt" in json.dumps(rec, ensure_ascii=False), "A. file_tags.json 에 써짐", str(rec))
    chk(any(r and str(pa) in r for r in refreshed), "A. 책갈피창 그 파일 줄 태그 갱신", str(refreshed))

    # ── B ──
    first = man[0]
    chip = next(x for x in row._chips if x.text().startswith("#" + first))
    QTest.mouseClick(chip, Qt.MouseButton.LeftButton)
    chk(first not in store.get_manual(str(pa)), "B. 칩 [×] — 수동 태그 빠짐", str(store.get_manual(str(pa))))
    store.set_auto(str(pa), ["autotag"])
    row.refresh()
    ach = [x for x in row._chips if x.objectName() == "note_chip_auto"]
    chk(len(ach) == 1 and ach[0].text().startswith("#autotag"), "B. 자동 태그는 회색 칩")
    QTest.mouseClick(ach[0], Qt.MouseButton.LeftButton)
    chk("autotag" not in [t.lower() for t in store.get(str(pa))] and "autotag" in store.get_rejected(str(pa)),
        "B. 자동 태그 빼기 → rejected(다시 붙지 않음)", str(store.get_rejected(str(pa))))
    n0, _ = note_of(pa)
    chk(n0 is None, "B. 태그만 바꿔서는 노트를 만들지 않는다(태그는 파일의 것)")

    # ── C ──
    pr = c.pane.projects
    pr.created.emit("Proj Alpha")
    pump(lambda: len(pr.selected()) == 1, 8)
    pr.created.emit("Proj Beta")
    pump(lambda: len(pr.selected()) == 2, 8)
    n, names = note_of(pa)
    chk(n is not None and names == ["Proj Alpha", "Proj Beta"], "C. 새 프로젝트 둘 — 본문 없이도 노트를 만들고 둘 다 고름", str(names))
    chk([x.text().split("  ")[0].removeprefix("› ") for x in pr._chips] == ["Proj Alpha", "Proj Beta"],
        "C. 칩으로 보임(261211-83 하위 칩 '› 이름 ×')", str([x.text() for x in pr._chips]))
    pr.created.emit("proj alpha")                     # 같은 이름(대소문자 무시)은 새로 만들지 않는다
    pump(timeout=0.8)
    chk(len(pr._all) == 2, "C. 같은 이름은 하나(대소문자 무시)", str([p["name"] for p in pr._all]))
    beta = next(x for x in pr._chips if x.text().removeprefix("› ").startswith("Proj Beta"))
    QTest.mouseClick(beta, Qt.MouseButton.LeftButton)
    pump(lambda: len(pr.selected()) == 1, 8)
    chk(note_of(pa)[1] == ["Proj Alpha"], "C. 칩 [×] 로 이 노트에서 빼기", str(note_of(pa)[1]))
    pr._fill_menu()
    acts = {a.text(): a for a in pr.menu.actions() if a.isCheckable()}
    chk(set(acts) == {"Proj Alpha", "Proj Beta"} and acts["Proj Alpha"].isChecked() and not acts["Proj Beta"].isChecked(),
        "C. [▾] 체크 목록 — 고른 것만 체크")
    acts["Proj Beta"].setChecked(True)
    pump(lambda: len(pr.selected()) == 2, 8)
    chk(note_of(pa)[1] == ["Proj Alpha", "Proj Beta"], "C. [▾] 에서 더 고르기(여러 개)")
    mw.open_pdf(pb)
    fx.wait_main_open(mw)
    pump(lambda: c.pane.lbl_name.text() == "tb.pdf" and not c.pane.editor.isReadOnly(), 8)
    chk(pr.selected() == [] and len(pr._all) == 2, "C. 다른 PDF 의 노트는 따로(목록은 같음)")
    pr.picked.emit([next(p["project_id"] for p in pr._all if p["name"] == "Proj Alpha")])
    pump(lambda: len(pr.selected()) == 1, 8)

    # ── D ──
    asked = []
    import viewer.notes.head as head
    head.confirm_delete_project = lambda parent, name, n: (asked.append((name, n)), True)[1]
    alpha = next(p["project_id"] for p in pr._all if p["name"] == "Proj Alpha")
    pr.removed.emit(alpha)
    pump(lambda: len(pr._all) == 1, 8)
    chk(asked == [("Proj Alpha", 2)], "D. 확인 창에 연결된 노트 수", str(asked))
    chk([p["name"] for p in pr._all] == ["Proj Beta"] and pr.selected() == [], "D. 지운 프로젝트는 목록·칩에서 빠짐")
    na, names_a = note_of(pa)
    nb, _ = note_of(pb)
    chk(na is not None and nb is not None and names_a == ["Proj Beta"], "D. 노트는 남고 연결만 끊김", str(names_a))

    # ── E ──
    chk(not _main_db, "E. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
finally:
    sqlite3.connect = _orig_connect
    try:
        mw.close()
    except Exception:
        pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
