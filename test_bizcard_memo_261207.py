# -*- coding: utf-8 -*-
"""명단 메모 — 넣은 명단 전체·고른 명단에 만난 일시·내용 (명함 SOT §5.35, D35, 261207-18).
가짜 명함·가짜 그림·임시 폴더·임시 명함 DB·시험 프로필만(명함 SOT §2.1 — 실제 명함 값 없음).

사용자 원문: "명함 추가시 추가 명단 전체에 대한 메모 삽입 여부를 물어 보기 (미팅 등으로 만난 사람들에 대한 일시와 메모 내용을 함께
입력할 경우 적용) · 리스트를 선택하여 마우스 옵션으로 해당 명단에 대한 메모 추가 (본화면 명함 리스트에서도 적용)"
결정(D35): 사람마다 메모 맨 위 · 대상은 [적용] 한 줄 모두 · 명함찾기 표·탭 사람 칸 + 명함 OCR 관리 확인 표.

A 글 꼴 — `[YYYY-MM-DD HH:MM] 내용`·빈 내용은 넣지 않음·맨 위(옛 메모와 빈 줄 하나)·없는 명함 건너뜀 · 창: 내용이 비면 [넣기] 꺼짐, 일시·내용으로 글
B 명함찾기 — 표에서 둘을 골라 실제 오른쪽 메뉴 신호 → `메모 추가 (2명)` → 그 둘만 맨 위에(셋째 그대로)·세부 칸에 보임 ·
  탭 사람 칸 메뉴에도 `메모 추가 (n명)`
C 명함 OCR 관리 — 줄 메뉴 `메모 추가 (1줄)` 는 그 줄 고침 기록에(이름 칸 풍선) · [적용] 뒤 '방금 넣은 명함 n장 모두에 메모' 창(창 모달,
  그동안 중복 검토는 기다림) → [넣기] 면 적용한 줄 모두 맨 위에(줄 메모는 그 아래) → 그다음 중복 검토 · [건너뛰기] 면 메모 그대로
수정 전 코드: `memo_entry`·메뉴 줄·`memo_add_rows`·물음 창이 없어 모두 실패.
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QItemSelectionModel, QDateTime, QDate, QTime
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu
from PyQt6.QtTest import QTest
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_memo_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_memo_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
for nm in ("information", "warning"):
    setattr(QMessageBox, nm, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump_until(fn, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not fn():
        app.processEvents()
        time.sleep(0.01)
    return fn()


shown = []
QMenu.exec = lambda self, *a, **k: shown.append(self)


def act(menu, prefix):
    return next((a for a in menu.actions() if a.text().startswith(prefix)), None)


try:
    from viewer.bizcard import people as P, store as S, importer as IM
    from viewer.bizcard.store import source_sig
    from viewer.bizcard import multisplit as M
    db = TMP / "local" / "bizcard.db"

    print("=== A 글 꼴 ===")
    E1 = "[2026-12-07 14:00] 가짜 세미나에서 만남"
    chk(P.memo_entry("2026-12-07 14:00", "  가짜 세미나에서 만남 \n") == E1 and P.memo_entry("2026-12-07 14:00", "  ") == "",
        "A 글 꼴 [일시] 내용·빈 내용은 빈 글")
    st = S.BizcardStore(db)
    a_id = P._insert_contact(st, {"name": "가짜갑", "phones": [("cell", "010-0000-0101")], "memo": "옛 메모"}, ["명함"])
    b_id = P._insert_contact(st, {"name": "가짜을", "phones": [("cell", "010-0000-0102")]}, ["명함"])
    c_id = P._insert_contact(st, {"name": "가짜병", "phones": [("cell", "010-0000-0103")]}, ["명함"])
    st.con.commit()
    n = P.add_memo(st, [a_id, 99999], E1)
    chk(n == 1 and P.card_by_id(st, a_id)["memo"] == E1 + "\n\n옛 메모" and P.add_memo(st, [b_id], "") == 0,
        "A 맨 위·옛 메모와 빈 줄 하나·없는 명함 건너뜀·빈 글은 안 넣음", repr(P.card_by_id(st, a_id)["memo"]))
    P.update_card(st, a_id, {"memo": "옛 메모"})
    st.close()
    from viewer.widgets.bizcard_memo_dialog import MemoAddDialog
    import viewer.widgets.bizcard_memo_dialog as MD
    d = MemoAddDialog(None, "머리", skip=True)
    off = not d.btn_ok.isEnabled()
    d.when.setDateTime(QDateTime(QDate(2026, 12, 7), QTime(14, 0)))
    d.body.insertPlainText("가짜 세미나에서 만남")   # 한글 keyClicks 는 프로세스를 죽인다(검사 도구) — 글 넣기로
    chk(off and d.btn_ok.isEnabled() and d.entry() == E1 and d.btn_no.text() == "건너뛰기",
        "A 창 — 내용이 비면 [넣기] 꺼짐, 치면 켜짐, 일시·내용으로 글", repr(d.entry()))
    d.deleteLater()

    print("\n=== B 명함찾기 ===")
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    from viewer.bizcard import face_thumb as FT
    FT._no_detector = True
    fd = BizcardFindDialog(None, db=db)
    fd.show()
    pump_until(lambda: fd.table.rowCount() >= 3, 10)
    fd._show_card_id(a_id)                              # 세부 칸 = 가짜갑(고르기 전에 — 보이기가 고른 줄을 바꾼다)
    sm = fd.table.selectionModel()
    fd.table.clearSelection()
    for cid in (a_id, b_id):
        sm.select(fd.table.model().index(fd.row_of_id(cid), 0),
                  QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    E2 = "[2026-12-07 15:30] 가짜 전시회"
    MD.ask_entry = lambda *a, **k: E2                   # 창 대신(창 자체는 A·C 가 본다)
    shown.clear()
    fd.table.customContextMenuRequested.emit(fd.table.visualRect(fd.table.model().index(fd.row_of_id(b_id), 0)).center())
    m = shown[-1] if shown else None
    a_memo = act(m, "메모 추가") if m else None
    chk(a_memo is not None and a_memo.text() == "메모 추가 (2명)", "B 표 오른쪽 메뉴에 '메모 추가 (2명)'", str([x.text() for x in m.actions()] if m else None))
    if a_memo is not None:
        a_memo.trigger()
    st = S.BizcardStore(db)
    ma, mb, mc = (P.card_by_id(st, i)["memo"] or "" for i in (a_id, b_id, c_id))
    st.close()
    chk(ma == E2 + "\n\n옛 메모" and mb == E2 and mc == "", "B 고른 둘만 메모 맨 위에(셋째 그대로)", repr((ma, mb, mc)))
    chk(fd._card and fd._card["id"] in (a_id, b_id) and fd.ed_memo.toPlainText().startswith(E2), "B 세부 칸 메모에도 보임",
        repr(fd.ed_memo.toPlainText()[:40]))
    from PyQt6.QtWidgets import QInputDialog
    QInputDialog.getText = staticmethod(lambda *a, **k: ("가짜모임", True))
    fd.fav_new_tab(cards=[P.card_by_id(fd._store(), c_id)])      # 새 즐겨찾기 탭에 사람 하나(그 탭으로 옮겨 감)
    fd._fav_fill()
    pump_until(lambda: fd.fav.count() >= 1, 5)
    if fd.fav.count():
        fd.fav.clearSelection()
        fd.fav.item(0).setSelected(True)
        shown.clear()
        fd.fav.customContextMenuRequested.emit(fd.fav.visualItemRect(fd.fav.item(0)).center())
    fm = shown[-1] if shown else None
    chk(fm is not None and act(fm, "메모 추가 (") is not None, "B 탭 사람 칸 메뉴에도 '메모 추가 (n명)'",
        str([x.text() for x in fm.actions()] if fm else None))
    fd.close()

    print("\n=== C 명함 OCR 관리 ===")
    F = TMP / "cards"
    F.mkdir()
    for i in ("A", "B"):                                  # `_1`·`_2` 는 앞·뒷면 짝이 되므로 피한다
        im = Image.new("RGB", (1100, 640), "white")
        ImageDraw.Draw(im).rectangle([70, 60, 600, 120], fill="black")
        im.save(F / ("가짜%s.jpg" % i), quality=85)
    st = S.BizcardStore(db)
    seen = {}
    for k, it in enumerate(IM.scan_folder(str(F))):
        st.recog_put(it.key, source_sig([it.pdf, it.front, it.back]),
                     {"name": "가짜새%d" % k, "company": "가짜사%d" % k, "phones": [["cell", "010-0000-02%02d" % k]],
                      "emails": [], "need_check": [], "rotated": 90 if k == 0 else 0})
        seen[os.path.normcase(os.path.abspath(it.front))] = source_sig([it.front])
    st.meta_set(M.SEEN_KEY, seen)
    st.close()
    from viewer.widgets import bizcard_import_dialog as BD
    dlg = BD.BizcardImportDialog(str(F), None, db=db)
    dlg.show()
    chk(pump_until(lambda: dlg.table.rowCount() == 2 and dlg._worker is not None and dlg._worker.done_event.is_set()
                   and all(it.result for it in dlg._items), 60), "C 표에 가짜 명함 둘(캐시)", str(dlg.table.rowCount()))
    pump_until(lambda: not dlg._multi_busy(), 20)
    for r in range(dlg.table.rowCount()):                  # 이름 칸을 사람이 고친 것처럼(빈 이름 줄은 적용되지 않는다)
        if not dlg.table.item(r, BD.C_NAME).text().strip():
            dlg.table.item(r, BD.C_NAME).setText("가짜새%d" % r)
    E3 = "[2026-12-06 10:00] 가짜 줄 메모"
    MD.ask_entry = lambda *a, **k: E3
    dlg.table.clearSelection()
    dlg.table.selectRow(0)
    shown.clear()
    dlg.table.customContextMenuRequested.emit(dlg.table.visualRect(dlg.table.model().index(0, 1)).center())
    rm = shown[-1] if shown else None
    ra = act(rm, "메모 추가") if rm else None
    chk(ra is not None and ra.text() == "메모 추가 (1줄)", "C 확인 표 줄 메뉴에 '메모 추가 (1줄)'", str([x.text() for x in rm.actions()] if rm else None))
    if ra is not None:
        ra.trigger()
    dlg.table.item(0, BD.C_TITLE).setText("가짜직함")     # 줄 메모를 둔 뒤 다른 칸을 고쳐도 남는다(_on_edit)
    tip = dlg.table.item(0, BD.C_NAME).toolTip()
    st = S.BizcardStore(db)
    import json as _json
    saved = [(_json.loads(r[0] or "{}")).get("memo_add") for r in st.con.execute("SELECT edit FROM recog").fetchall()]
    saved = next((x for x in saved if x), None)
    st.close()
    chk((dlg._items[0].edit or {}).get("memo_add") == [E3] and saved == [E3] and E3 in tip,
        "C 줄 메모는 그 줄 고침 기록에(칸을 더 고쳐도 남음·DB 에도)·이름 칸 풍선", repr((tip, saved)))
    vals = dlg._row_values(0)
    chk(vals.get("rotated") == 90 and vals.get("memo_add") == [E3], "C 적용 줄 값에 rotated·memo_add(261207-19·-18)", str({k: vals.get(k) for k in ("rotated", "memo_add")}))
    calls = []

    class _FD:
        def open_dupes(self, exec_=True, focus=None):
            calls.append(set(focus or ()))
    dlg._mw = type("H", (), {"find_dlg": _FD(), "_thread_keep": []})()
    dlg._apply()
    md = getattr(dlg, "memo_dlg", None)
    waited = md is not None and md.isVisible() and getattr(dlg, "_dupe_worker", None) is None
    chk(waited and md.isModal() and md.btn_no.text() == "건너뛰기", "C [적용] 뒤 메모 물음 창(창 모달·[건너뛰기])·그동안 중복 검토는 기다림",
        str((md, getattr(dlg, "applied", None), getattr(dlg, "_apply_box", None))))
    E4 = "[2026-12-07 09:00] 가짜 미팅"
    if md is not None:
        md.when.setDateTime(QDateTime(QDate(2026, 12, 7), QTime(9, 0)))
        md.body.insertPlainText("가짜 미팅")
        QTest.mouseClick(md.btn_ok, Qt.MouseButton.LeftButton)
    pump_until(lambda: getattr(dlg, "dupe_groups_n", None) is not None, 30)
    st = S.BizcardStore(db)
    rows = [st.card_by_src(it.key) for it in dlg._items]
    memos = [(r or {}).get("memo") or "" for r in rows]
    st.close()
    chk(all(r for r in rows) and memos[0] == E4 + "\n\n" + E3 and memos[1] == E4,
        "C [넣기] — 적용한 줄 모두 맨 위에(줄 메모는 그 아래)", repr(memos))
    chk(getattr(dlg, "dupe_groups_n", None) is not None, "C 메모 창이 닫힌 뒤 중복 검토로 넘어감")
    dlg.dupe_groups_n = None
    dlg._apply()                                        # 다시 적용 — [건너뛰기]
    md2 = getattr(dlg, "memo_dlg", None)
    if md2 is not None:
        QTest.mouseClick(md2.btn_no, Qt.MouseButton.LeftButton)
    pump_until(lambda: getattr(dlg, "dupe_groups_n", None) is not None, 30)
    st = S.BizcardStore(db)
    memos2 = [(st.card_by_src(it.key) or {}).get("memo") or "" for it in dlg._items]
    st.close()
    chk(md2 is not None and memos2 == memos and dlg.dupe_groups_n is not None,
        "C [건너뛰기] — 메모 그대로(줄 메모도 겹쳐 넣지 않음)·중복 검토는 그대로", repr(memos2))
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
