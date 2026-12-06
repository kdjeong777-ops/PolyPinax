# -*- coding: utf-8 -*-
"""열람 이력 — 본 위치에서 열기·세션 행·이동/복사 따라가기·지문·외장 암호화·문서 정보 창 '이력' (261205-54, 열람 이력 SOT §11).

실제 MainWindow·실제 책갈피창 누름·실제 문서 정보 창으로(오프스크린, 시험 설정 폴더 — 검사 작성 SOT §14.7.2 의 3).
A. 기본 끔 — 쪽을 넘긴 뒤 다른 파일 → 다시 파일 줄 누름이 첫 쪽, history.db 를 만들지 않는다
B. 켜면 — 파일 줄 누름이 지난 쪽에서, 목차 줄은 그 목차 쪽 그대로, `open_pdf`(쪽 없음)도 지난 쪽, 쪽을 준 열기는 그 쪽
   · 여러 파일 열기(`open_pdfs`)의 첫 파일·Shift+열기 새 창(`--page` 없음)도 지난 쪽, '이 문서를 새 창으로' 는 0 쪽도 넘김(261205-77)
C. 세션 행 — 시작·끝·본 쪽 수·꾸민 쪽(`_hist_record`)·짧고 꾸밈 없는 세션은 행을 남기지 않음(본 위치는 남김)
D. 앱 안 이동·복사(`file_carry.carry_records`) 따라감 · 탐색기 이동(지문)·복사 따라감
E. 외장 드라이브(시험 루트) — 파일에 이름·경로 평문 없음, 다른 컴퓨터 흉내(기억 지움)면 풀리지 않음 → 암호로 풀면 기억,
   복구 키로도 풀림, 다른 컴퓨터의 옛 암호가 새 암호를 덮지 않음(pw_at)
F. 문서 정보 창 — 왼쪽 목록 '문서 정보'·'이력', 이력 표 행 누름 → 끝 쪽·시작 쪽 칸 → 시작 쪽, 선택 삭제·전체 삭제(확인 창 [예])
G. 메인 스레드는 history.db 를 열지 않는다
"""
import os, sys, tempfile, threading, time, traceback, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("read_history")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더(history.db·history_keys.json)를 쓰지 않는다
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "열람 이력", echo=False)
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


import sqlite3
_main_db = []
_orig_connect = sqlite3.connect


_ME = os.path.basename(__file__)


def _spy_connect(*a, **k):
    """앱이 메인에서 history.db 를 열면 남긴다 — 이 검사가 직접 부른 도우미(배경 일을 메인에서 바로 돌린 것)는 뺀다."""
    if threading.current_thread() is threading.main_thread() and "history.db" in str(a[:1]):
        st = traceback.extract_stack()[:-1]
        for fr in reversed(st):
            b = os.path.basename(fr.filename)
            if b in ("read_history.py", "dbutil.py", "file_carry.py"):
                continue
            if b != _ME:
                _main_db.append("".join(traceback.format_list(st[-6:])))
            break
    return _orig_connect(*a, **k)


sqlite3.connect = _spy_connect

tmp = Path(tempfile.mkdtemp(prefix="polypdf_rh_"))
fx.autotag_off()
from viewer import read_history as rh
from viewer.app import MainWindow
from viewer import read_history_controller as rhc
chk(rhc._is_temp(str(tmp / "x.pdf")), "0 임시 폴더 파일은 기록하지 않는다(_is_temp)")
rhc._is_temp = lambda p: False                 # 시험 파일은 임시 폴더에 — 그 판정만 끈다

QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)   # 지우기 확인 창 [예]

try:
    import fitz
    folder = tmp / "docs"
    folder.mkdir()

    def make(name, n):
        d = fitz.open()
        for i in range(n):
            d.new_page().insert_text((72, 100), "%s page %d" % (name, i + 1))
        d.set_toc([[1, "Chapter A", 1], [1, "Chapter B", 6]])
        p = folder / name
        d.save(str(p)); d.close()
        return str(p)

    pa = make("가.pdf", 10)
    pb = make("나.pdf", 8)

    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); pump()
    mv = mw.main_view
    bt = mw.bookmark_tree
    mw.open_folder(folder); pump(lambda: bt.tree.topLevelItemCount() >= 1, 10)

    def file_row(path):
        from viewer.pathutil import norm_key
        it = None
        for i in range(bt.tree.topLevelItemCount()):
            stack = [bt.tree.topLevelItem(i)]
            while stack:
                x = stack.pop()
                if x.data(0, bt.DATA_FILE) and norm_key(x.data(0, bt.DATA_FILE)) == norm_key(path) and bt._is_file_row(x):
                    return x
                stack.extend(x.child(j) for j in range(x.childCount()))
        return it

    def click_file(path):
        it = file_row(path)
        bt.tree.setCurrentItem(it)
        bt._on_activated(it, 0)
        pump(lambda: mv.current_file() and Path(mv.current_file()) == Path(path), 10)
        fx.wait_main_open(mw); pump()

    # ── A. 기본 끔 ─────────────────────────────────────────────────
    chk(mw._rh_on() is False, "A 기본은 꺼짐")
    click_file(pa); mv.go_to_page(6); pump()
    click_file(pb); click_file(pa)
    chk(mv.current_page() == 0, "A 꺼져 있으면 파일 줄 누름은 첫 쪽", mv.current_page())
    if mw._rh_q is not None:
        mw._rh_q.flush(5)
    chk(not rh.central_path().exists(), "A 꺼져 있으면 history.db 를 만들지 않는다")

    # ── B. 켜기 ───────────────────────────────────────────────────
    rh.EXTRA_DRIVE_ROOTS[:] = []
    mw._apply_prefs(dict(mw._prefs, read_history={"on": True, "drive": False, "name": "시험사람"}), only_changed=True)
    chk(mw._rh_timer.isActive(), "B 켜면 시간 재기 타이머")
    click_file(pa); mv.go_to_page(6); pump()
    s = mw._rh_sess[0]
    s.active_s = 30.0                               # 실제로 본 시간(타이머 대신 — 시간 재기는 C 에서)
    click_file(pb); mv.go_to_page(3); pump()
    click_file(pa)
    chk(mv.current_page() == 6, "B 켜면 파일 줄 누름이 지난번 본 쪽(7쪽)에서", mv.current_page())
    # 목차 줄 — 그 목차 쪽 그대로
    it = file_row(pb); it.setExpanded(True); pump(lambda: it.childCount() >= 2 and it.child(0).data(0, bt.DATA_PAGE) is not None, 5)
    toc = it.child(1) if it.childCount() >= 2 else None
    if toc is not None:
        bt.tree.setCurrentItem(toc); bt._on_activated(toc, 0)
        pump(lambda: Path(mv.current_file() or "") == Path(pb), 10); fx.wait_main_open(mw); pump()
        chk(mv.current_page() == int(toc.data(0, bt.DATA_PAGE) or 0), "B 목차 줄은 그 목차 쪽(본 위치가 아님)",
            (mv.current_page(), toc.data(0, bt.DATA_PAGE)))
    else:
        chk(False, "B 목차 줄을 찾음")
    mw.open_pdf(Path(pa)); fx.wait_main_open(mw); pump()
    chk(mv.current_page() == 6, "B open_pdf(쪽 없음)도 지난 쪽", mv.current_page())
    mw.open_pdf(Path(pb), page=1); fx.wait_main_open(mw); pump()
    chk(mv.current_page() == 1, "B 쪽을 준 열기는 그 쪽", mv.current_page())
    # 261205-77 — 여러 파일 열기(open_pdfs)의 첫 파일·Shift+열기 새 창(--page 없음)도 지난 쪽, '이 문서를 새 창으로' 는 넘긴 쪽(0 도)
    mw.open_pdfs([pa, pb]); fx.wait_main_open(mw); pump()
    chk(Path(mv.current_file() or "") == Path(pa) and mv.current_page() == 6, "B 여러 파일 열기의 첫 파일도 지난 쪽(261205-77)",
        mv.current_page())
    from viewer import new_window
    for label, args in (("파일만", new_window.build_args(file=pa)), ("폴더와 함께", new_window.build_args(file=pa, folder=str(folder)))):
        mw.open_pdf(Path(pb), page=1); fx.wait_main_open(mw); pump()
        o, rest = new_window.parse(args)
        mw._nw_open(o, [p for p in rest if p.lower().endswith(".pdf")], [])
        pump(lambda: Path(mv.current_file() or "") == Path(pa), 10); fx.wait_main_open(mw); pump()
        chk(mv.current_page() == 6, "B Shift+열기 새 창(%s, --page 없음)도 지난 쪽(261205-77)" % label, mv.current_page())
    mw.open_pdf(Path(pb), page=1); fx.wait_main_open(mw); pump()
    o, _r = new_window.parse(new_window.build_args(file=pa, page=0))
    mw._nw_open(o, [p for p in _r if p.lower().endswith(".pdf")], [])
    pump(lambda: Path(mv.current_file() or "") == Path(pa), 10); fx.wait_main_open(mw); pump()
    chk(o["page"] == 0 and mv.current_page() == 0, "B [새 창](0 쪽)은 실제로 연 창도 0 쪽 — 본 위치(7쪽)가 아님(261205-83)",
        (o["page"], mv.current_page()))
    mw.open_folder(folder); pump(lambda: file_row(pa) is not None, 10)

    # ── C. 세션 행 ────────────────────────────────────────────────
    click_file(pa)
    s = mw._rh_sess[0]
    start = mv.current_page()
    mv.go_to_page(2); pump(); mv.go_to_page(3); pump()
    mw._hist_record(pa, "drawings", 3, [], [{"k": 1}])
    mw._hist_record(pa, "drawings", 2, [], [{"k": 1}])
    mw._hist_record(pa, "drawings", 3, [{"k": 1}], [])
    # 실제 타이머 한 번 — 창이 앞에 없으면(오프스크린) 세지 않는다: 셈 자체는 직접
    s.active_s = 125.0
    uid = s.uid
    click_file(pb)                                   # A 세션 끝
    mw._rh_q.flush(5)
    st = rh.CentralStore()
    rows = {r["uid"]: r for r in st.sessions(rh.norm(pa))}
    st.close()
    r = rows.get(uid)
    chk(r is not None, "C 세션 행이 남는다")
    if r:
        chk(r["start_page"] == start and r["end_page"] == 3, "C 시작·끝 쪽", (r["start_page"], r["end_page"], start))
        chk(r["pages_seen"] == len({start, 2, 3}), "C 본 쪽 수", r["pages_seen"])
        chk(r["deco_pages"] == 2, "C 꾸민 쪽 수(서로 다른 쪽)", r["deco_pages"])
        chk(r["user"] == "시험사람", "C 이력 이름", r["user"])
    # 짧은 세션: pb 를 잠깐 보고 바로 다른 파일
    sb = mw._rh_sess[0]; ub = sb.uid
    mv.go_to_page(5); pump()
    click_file(pa); mw._rh_q.flush(5)
    st = rh.CentralStore()
    chk(all(x["uid"] != ub for x in st.sessions(rh.norm(pb))), "C 짧고 꾸밈 없는 세션은 행을 남기지 않는다")
    chk((st.position(rh.norm(pb)) or {}).get("page") == 5, "C 그래도 본 위치는 남긴다", st.position(rh.norm(pb)))
    st.close()

    # ── D. 이동·복사 ──────────────────────────────────────────────
    from viewer import file_carry
    click_file(pb); mw._rh_q.flush(5)
    click_file(pa); mw._rh_q.flush(5)               # 옮길 파일(나)은 닫힌 채로
    moved = folder / "다.pdf"
    import shutil
    shutil.copy2(pb, moved)                         # 앱이 쥔 파일이라 옮기지 못함 — 기록 옮기기만 본다(파일은 사본)
    file_carry.carry_records([(pb, str(moved))])
    st = rh.CentralStore()
    chk((st.position(rh.norm(str(moved))) or {}).get("page") == 5 and st.position(rh.norm(pb)) is None,
        "D 앱 안 이동 — 본 위치가 새 경로로", st.position(rh.norm(str(moved))))
    copied = folder / "라.pdf"
    import shutil
    shutil.copy2(moved, copied)
    file_carry.carry_records([(str(moved), str(copied))], copy=True)
    chk((st.position(rh.norm(str(copied))) or {}).get("page") == 5 and st.position(rh.norm(str(moved))) is not None,
        "D 앱 안 복사 — 사본에도, 원본 그대로")
    # 탐색기 이동(앱 모름) — 지문으로
    out = tmp / "elsewhere"; out.mkdir()
    ex = out / "옮김.pdf"
    os.replace(copied, ex)
    got = rh.lookup_job(str(ex), "시험사람", False)
    chk(got.get("page") == 5, "D 탐색기 이동 — 지문으로 본 위치를 잇는다", got)
    chk(st.position(rh.norm(str(copied))) is None, "D 옛 파일이 없으면 이동으로(옛 키 없음)")
    ex2 = out / "복사본.pdf"
    shutil.copy2(ex, ex2)
    got = rh.lookup_job(str(ex2), "시험사람", False)
    chk(got.get("page") == 5 and st.position(rh.norm(str(ex))) is not None, "D 탐색기 복사 — 옛 파일이 있으면 복사로", got)
    st.close()

    # ── E. 외장 드라이브 ─────────────────────────────────────────
    ext = tmp / "외장"; (ext / "자료").mkdir(parents=True)
    pe = ext / "자료" / "비밀문서.pdf"
    shutil.copy2(pa, pe)
    rh.EXTRA_DRIVE_ROOTS[:] = [str(ext)]
    chk(rh.drive_root(str(pe)) == str(ext), "E 시험 루트를 외장으로 본다")
    rh.keyring_set("pw-one", rh.new_recovery_key(), 100.0)
    pw1, rk1, _ = rh.keyring_get()
    rec = {"uid": rh.new_uid(), "user": "시험사람", "host": "PC1", "opened": 1.0, "closed": 2.0, "start_page": 0,
           "end_page": 4, "pages_seen": 5, "active_s": 60.0, "deco_pages": 0}
    r0 = rh.save_job(str(pe), rec, {"page": 4, "at": rh.now(), "user": "시험사람"}, True)
    f = rh.drive_file(str(ext), "시험사람")
    chk(r0 is None and f.exists(), "E 외장 이력 파일을 쓴다", r0)
    raw = f.read_bytes() if f.exists() else b""
    chk(b"\xeb\xb9\x84\xeb\xb0\x80" not in raw and "비밀문서".encode("utf-8") not in raw and b"PC1" not in raw
        and "시험사람".encode("utf-8") not in raw and "시험사람" not in f.name,
        "E 파일·파일 이름에 이름·경로·컴퓨터 평문이 없다")
    # 다른 컴퓨터 흉내 — 중앙 DB·기억 없음
    rh.keyring_clear()
    other_db = tmp / "other.db"
    got = rh.lookup_job(str(pe), "시험사람", True, db_path=other_db)
    chk(got.get("locked") == str(ext) and got.get("page") is None, "E 기억이 없으면 풀리지 않는다(locked)", got)
    try:
        rh.drive_unlock(f, "틀린암호", "")
        chk(False, "E 틀린 암호는 거절")
    except rh.DriveLocked:
        chk(True, "E 틀린 암호는 거절")
    rh.drive_unlock(f, "pw-one", "")
    got = rh.lookup_job(str(pe), "시험사람", True, db_path=other_db)
    chk(got.get("page") == 4, "E 암호로 풀면 그 컴퓨터에서 본 위치를 읽는다", got)
    chk(rh.keyring_get()[1] == rh.norm_recovery(rk1), "E 암호로 푼 컴퓨터가 복구 키를 배운다")
    # 복구 키로 — 암호를 잊은 컴퓨터
    rh.keyring_clear()
    rh.drive_unlock(f, "", rk1)
    got = rh.lookup_job(str(pe), "시험사람", True, db_path=other_db)
    chk(got.get("page") == 4, "E 복구 키로도 풀린다", got)
    # 암호 바꾸기(PC-A, 늦은 시각) → PC-B 의 옛 암호가 덮지 않는다
    rh.keyring_set("pw-two", rk1, 200.0)
    rh.save_job(str(pe), None, {"page": 6, "at": rh.now(), "user": "시험사람"}, True, db_path=other_db)
    rh.keyring_set("pw-one", rk1, 100.0)            # 옛 암호를 아는 PC-B(복구 키도 앎)
    rh.save_job(str(pe), None, {"page": 7, "at": rh.now(), "user": "시험사람"}, True, db_path=other_db)
    rh.keyring_clear()
    try:
        rh.drive_load(f, "pw-two", "")
        ok_new = True
    except rh.DriveLocked:
        ok_new = False
    chk(ok_new, "E 다른 컴퓨터의 옛 암호가 새 암호를 덮지 않는다(pw_at)")

    # ── F. 문서 정보 창 ───────────────────────────────────────────
    rh.EXTRA_DRIVE_ROOTS[:] = []
    click_file(pa); mw._rh_q.flush(5); pump()
    s = mw._rh_sess[0]; s.active_s = 40.0
    mv.go_to_page(8); pump()
    mw.show_doc_info(0); pump()
    dlg = mw._doc_info_dlg
    nav = dlg.findChild(type(dlg._nav), "doc_info_groups")
    chk(nav is not None and [nav.item(i).text() for i in range(nav.count())] == ["문서 정보", "이력"],
        "F 왼쪽 목록 '문서 정보'·'이력'")
    nav.setCurrentRow(1); pump()
    t = dlg._hist_table
    chk(pump(lambda: t.rowCount() >= 2, 5), "F 이력 표에 지금 세션 + 지난 세션", t.rowCount())
    chk("(지금)" in (t.item(0, 0).text() if t.rowCount() else ""), "F 지금 세션이 맨 위 '(지금)'")
    # 지난 세션(C 의 행) — 끝 쪽 4(0부터 3)
    rowc = next((i for i, d in enumerate(dlg._hist_rows) if d.get("uid") == uid), -1)
    chk(rowc >= 0, "F C 의 세션 행이 보인다")
    if rowc >= 0:
        rect = t.visualRect(t.model().index(rowc, 0))
        from PyQt6.QtTest import QTest
        QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center()); pump()
        chk(mv.current_page() == 3, "F 행 누름 → 끝 쪽", mv.current_page())
        rect = t.visualRect(t.model().index(rowc, 2))
        QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center()); pump()
        chk(mv.current_page() == start, "F 시작 쪽 칸 → 시작 쪽", (mv.current_page(), start))
        n0 = t.rowCount()
        t.clearSelection(); t.selectRow(rowc); pump()
        chk(dlg._hist_del_sel.isEnabled(), "F 고르면 [선택 삭제] 켜짐")
        dlg._hist_del_sel.click()
        mw._rh_q.flush(5)
        chk(pump(lambda: t.rowCount() == n0 - 1, 5), "F 선택 삭제", (n0, t.rowCount()))
        dlg._hist_del_all.click()
        mw._rh_q.flush(5); pump(lambda: t.rowCount() <= 1, 5)
        st = rh.CentralStore()
        chk(not st.sessions(rh.norm(pa)), "F 전체 삭제 — 이 파일의 행이 없다", len(st.sessions(rh.norm(pa))))
        st.close()

    chk(not _main_db, "G 메인 스레드에서 history.db 를 열지 않는다", (_main_db[:1]))
finally:
    try:
        rh.keyring_clear()
        if "mw" in dir() and mw._rh_q is not None:
            mw._rh_q.flush(3)
    except Exception:
        pass

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(0 if not fails else 1)
