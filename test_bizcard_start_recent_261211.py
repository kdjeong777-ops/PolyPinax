# -*- coding: utf-8 -*-
"""명함찾기 처음 열 때 — '최근' 탭의 첫 사람을 골라 세부에 보인다 (명함찾기 SOT §5.24.2 '처음 열 때', 261211-17).
가짜 명함·임시 명함 DB·시험 프로필만(명함 SOT §2.1 의 7 — 실제 명함 값 없음).

사용자 원문: "명함 프로그램이 처음 띄워질 때 '최근'탭의 첫번째 사람이 선택되어 있도록 해."
결정(사용자 2026-12-11): 창을 새로 열 때마다 늘 '최근' + 첫 사람(지난 탭 `fav_tab` 은 시작에 쓰지 않음) ·
이미 떠 있는 창을 앞으로 불러올 때는 보던 사람 그대로.

A 지난 탭이 즐겨찾기여도 새로 열면 '최근' 탭 · 그 첫 사람(가장 최근에 본) = 사람 칸 고른 칸·목록 표 고른 줄·세부 이름 칸
B '최근' 이 비었으면 사람 칸에서 아무것도 고르지 않음
C 이미 열린 창을 숨겼다 다시 보이면 보던 사람 그대로(다시 고르지 않음)
수정 전 코드: 지난 탭(즐겨찾기)으로 열리고 목록 표 첫 줄(이름 차례)을 보여 A 실패.
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_start_recent_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_start_recent_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=5.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.4:
            return True
        time.sleep(0.01)
    return bool(cond and cond())


try:
    from viewer.bizcard import people as P, store as S
    db = TMP / "local" / "bizcard.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    st = S.BizcardStore(db)
    P.apply_import(st, [{"name": n, "company": "가짜상사", "phones": [("cell", "010-0000-%04d" % i)], "emails": [], "urls": []}
                        for i, n in enumerate(("가나가짜", "다라가짜", "마바가짜", "사아가짜"), 1)], "주소록", "google")
    ids = {r["name"]: r["id"] for r in st.con.execute("SELECT id, name FROM cards").fetchall()}
    P.fav_init(st, "즐겨찾기")
    gid = st.con.execute("SELECT id FROM fav_groups ORDER BY pos LIMIT 1").fetchone()[0]
    P.fav_add(st, gid, [ids["가나가짜"]])
    import datetime
    now = datetime.datetime.now()
    for k, n in enumerate(("다라가짜", "사아가짜", "마바가짜")):     # 마바가짜가 가장 최근
        P.recent_add(st, ids[n], (now - datetime.timedelta(minutes=30 - k * 10)).strftime("%Y-%m-%d %H:%M:%S"))
    st.meta_set("fav_tab", gid)                           # 지난번엔 즐겨찾기 탭을 보고 닫음
    st.close()

    from viewer.widgets import bizcard_find_dialog as FD
    print("=== A. 새로 열면 '최근' 첫 사람 ===")
    fd = FD.BizcardFindDialog(None, db=db)
    fd.resize(1100, 760)
    fd.show()
    want = ids["마바가짜"]
    pump(lambda: fd._card is not None and fd._card.get("id") == want, 5)
    chk(fd._fav_gid() == FD.RECENT, "A 지난 탭이 즐겨찾기여도 '최근' 탭으로", str(fd._fav_gid()))
    it = fd.fav.currentItem()
    chk(it is not None and it.isSelected() and fd.fav.currentRow() == 0 and it.data(FD.ROLE) == want,
        "A 사람 칸 첫 사람(가장 최근에 본)이 골라짐", str(it and (fd.fav.currentRow(), it.text())))
    r = fd.table.currentRow()
    chk(r >= 0 and (fd._card_at(r) or {}).get("id") == want, "A 목록 표도 그 사람 줄", str(r))
    chk(fd._card is not None and fd._card.get("id") == want and fd.eds["name"].text() == "마바가짜", "A 세부에 그 사람",
        str(fd._card and fd._card.get("name")))

    print("=== C. 이미 열린 창을 다시 보이면 그대로 ===")
    other = ids["다라가짜"]
    fd._show_card_id(other)
    pump(None)
    fd.hide()
    pump(None)
    fd.show()
    pump(None)
    chk(fd._card is not None and fd._card.get("id") == other, "C 다시 보여도 보던 사람 그대로", str(fd._card and fd._card.get("name")))
    fd.close()
    pump(None)

    print("=== B. '최근' 이 비었으면 고르지 않음 ===")
    st = S.BizcardStore(db)
    P.recent_clear(st)
    st.close()
    fd2 = FD.BizcardFindDialog(None, db=db)
    fd2.show()
    pump(None)
    chk(fd2._fav_gid() == FD.RECENT and fd2.fav.count() == 0 and fd2.fav.currentRow() == -1 and not fd2.fav.selectedItems(),
        "B '최근' 탭·사람 칸 비었고 고른 것 없음", str((fd2._fav_gid(), fd2.fav.count())))
    fd2.close()
    pump(None)
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails), flush=True)
os._exit(1 if fails else 0)
