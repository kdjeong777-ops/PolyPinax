# -*- coding: utf-8 -*-
"""새 명함 중복 덧고침 (명함 SOT §5.10 '새 명함끼리 중복', 261129-26) — 가짜 명함 그림·임시 폴더·임시 DB·시험용 휴지통만.

A 입력한 사진이 많을 때도 같은 이름·같은 휴대폰 짝이 모두 묶임(표를 다 채운 뒤에 묶음)
A2 같은 휴대폰 짝 + 이름·회사만 같은 셋째 — 종전엔 묶음 전체가 확실해야 합치기라 확실한 짝도 따로 둠으로 남았다:
   이제 짝은 합치기, 셋째만 따로 둠(합치지 않음)
B 확인 표 줄 오른쪽 메뉴 '삭제' — 그 줄만(원본 휴지통·적용 전이면 변경 기록), 지운 뒤 다음 줄(마지막이면 앞 줄)을 고름
C 지운 뒤에도 명함 OCR 관리 창이 활성(PolyCardex 진행 창이 명함찾기 창을 앞으로 올리던 것)
D 정리(합치기)가 걸린 대표 줄을 [적용] 전에 지우면 숨긴 줄도 각각 변경 기록에(261129-28)
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu, QDialog
from PyQt6.QtTest import QTest
from pathlib import Path
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_ndfix_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_ndfix_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
TR = TMP / "trash"
TR.mkdir()
import viewer.widgets.bookmark_tree as _btm


def slow_trash():
    def f(p):
        time.sleep(0.6)                                   # 진행 창이 보일 만큼(0.3초 뒤 보임)
        shutil.move(p, str(TR / Path(p).name))
    return f
_btm._trash_fn = slow_trash                                # 시험용 휴지통
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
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


def pic(path, shade):
    im = Image.new("RGB", (900, 520), (255, shade % 256, (shade * 7) % 256))
    ImageDraw.Draw(im).rectangle((40, 40, 300 + shade % 400, 200), outline="black", width=4)
    im.save(path, quality=90)


def fake_res(d):
    r = dict(d, need_check=[], emails=d.get("emails", []))
    r["name_cands"] = [{"text": d["name"], "score": 1.0}] if d.get("name") else []
    r["company_cands"] = [{"text": d["company"], "score": 1.0}] if d.get("company") else []
    return r


try:
    from viewer.bizcard import importer as IM, store as S, multisplit as M, history as H
    from viewer.bizcard.store import source_sig
    from viewer.widgets import bizcard_import_dialog as BD
    F = TMP / "cards"
    F.mkdir()
    CARDS = {}
    for i in range(120):                                  # 서로 다른 사람 120 — 표 채우기가 여러 번에 나뉠 만큼
        CARDS["가짜%03d.jpg" % i] = {"name": "가짜%03d" % i, "company": "가짜상사", "phones": [["cell", "010-0000-%04d" % i]]}
    for i in (3, 57, 118):                                # 같은 이름·같은 휴대폰(꼴만 다름) 짝 — 표 앞·가운데·끝
        CARDS["가짜%03d_또.jpg" % i] = {"name": "가짜%03d" % i, "company": "", "phones": [["cell", "010 0000 %04d" % i]]}
    CARDS["가짜003_셋.jpg"] = {"name": "가짜003", "company": "가짜상사", "phones": []}   # 이름·회사만 같음(휴대폰 못 읽음)
    for k, n in enumerate(sorted(CARDS)):
        pic(F / n, k)
    db = TMP / "local" / "bizcard.db"
    st = S.BizcardStore(db)
    seen = {}
    for it in IM.scan_folder(str(F)):
        st.recog_put(it.key, source_sig([it.pdf, it.front, it.back]), fake_res(CARDS[os.path.basename(it.front)]))
        seen[os.path.normcase(os.path.abspath(it.front))] = source_sig([it.front])
    st.meta_set(M.SEEN_KEY, seen)
    st.close()

    print("=== A 다 채운 뒤에 묶기 ===")
    only = [str(F / n) for n in sorted(CARDS)]
    dlg = BD.BizcardImportDialog(str(F), None, db=db, only=only)
    dlg.show()
    ok = pump_until(lambda: getattr(dlg, "newdupe_dlg", None) is not None and dlg.newdupe_dlg.isVisible(), 60)
    groups = [sorted(c["name"] for c in g["cards"]) for g in (dlg.newdupe_dlg.groups if ok else [])]
    chk(ok and len(groups) == 3 and all(len(set(g)) == 1 and len(g) in (2, 3) for g in groups),
        "A 같은 이름·같은 휴대폰 짝 셋이 모두 묶음(표 앞·가운데·끝)", str(groups))
    print("\n=== A2 확실한 짝은 합치기, 셋째만 따로 둠 ===")
    nd = dlg.newdupe_dlg if ok else None
    g3 = next((gi for gi, g in enumerate(nd.groups) if len(g["cards"]) == 3), None) if nd else None
    if g3 is not None:
        names = {c["id"]: c for c in nd.groups[g3]["cards"]}
        ch = nd.choices()[g3]
        members = getattr(nd, "non_reps", None) or getattr(nd, "members", nd.others)   # 대표 밖 모두(non_reps, 261129-35 이름 바꿈) — 수정 전 코드에도 돌게
        kept = [c["id"] for c in members(g3) if nd.uses[g3].get(c["id"]) == "keep"]
        chk(ch["action"] == "merge" and len(ch["others"]) == 1 and len(kept) == 1 and not names[kept[0]]["phones"],
            "A2 같은 휴대폰 짝은 합치기, 휴대폰 없는 셋째만 따로 둠(합치지 않음)", str((ch["action"], ch["others"], kept)))
        pf = (ch["plan"] or {}).get("fields") or {}
        chk("가짜상사" == pf.get("company") and len(pf.get("phones") or []) == 1, "A2 합친 값은 짝끼리만")
    else:
        chk(False, "A2 셋 묶음이 있음")
    if ok:
        dlg.newdupe_dlg.reject()
        pump_until(lambda: not dlg.newdupe_dlg.isVisible(), 5)

    print("\n=== B 확인 표 오른쪽 메뉴 '삭제' — 그 줄만 ===")
    from viewer.bizcard.standalone import Host                 # PolyCardex 호스트의 휴지통(진행 창)을 그대로
    other = QDialog()
    other.setWindowTitle("명함찾기 흉내")
    other.show()

    class _H:
        find_dlg = other
        _thread_keep = []
    h = _H()

    def host_trash(paths, photo=True):
        out = Host._trash_bg(h, paths, photo)
        other.activateWindow()                                  # 실제 Windows: 진행 창이 닫히면 그 부모(명함찾기)가 활성 — 오프스크린은 흉내
        return out
    h._trash_bg = host_trash
    dlg._mw = h
    dlg.raise_()
    dlg.activateWindow()
    pump_until(lambda: QApplication.activeWindow() is dlg, 3)
    names = [os.path.basename(it.front) for it in dlg._items]
    r = names.index("가짜010.jpg")
    dlg.table.selectRow(r + 1)                                  # 다른 줄을 고른 채 — 누른 줄만 지운다
    dlg.table.scrollTo(dlg.table.model().index(r, BD.C_NAME))
    rect = dlg.table.visualRect(dlg.table.model().index(r, BD.C_NAME))
    picked = {}

    def choose():
        m = next((w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and w.isVisible()), None)
        if m is None:
            QTimer.singleShot(50, choose)
            return
        picked["acts"] = [a.text() for a in m.actions() if a.text()]
        act = next((a for a in m.actions() if a.text() == "삭제"), None)
        if act is not None:
            act.trigger()
        m.close()
    QTimer.singleShot(50, choose)
    n0 = len(dlg._items)
    vp = dlg.table.viewport()
    from PyQt6.QtGui import QContextMenuEvent
    QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, rect.center(), vp.mapToGlobal(rect.center())))
    pump_until(lambda: len(dlg._items) == n0 - 1, 15)
    names2 = [os.path.basename(it.front) for it in dlg._items]
    chk("삭제" in (picked.get("acts") or []), "B 줄 오른쪽 메뉴에 '삭제'", str(picked))
    chk(len(names2) == n0 - 1 and "가짜010.jpg" not in names2 and "가짜011.jpg" in names2, "B 누른 줄만 지움(고른 다른 줄은 그대로)", str(n0 - len(names2)))
    chk((TR / "가짜010.jpg").exists() and not (F / "가짜010.jpg").exists(), "B 원본은 휴지통")
    cur = dlg._items[dlg.table.currentRow()] if dlg.table.currentRow() >= 0 else None
    chk(cur is not None and os.path.basename(cur.front) == "가짜011.jpg", "B 지운 뒤 다음 줄을 고름",
        os.path.basename(cur.front) if cur else "없음")
    pump_until(lambda: False, 0.5)
    chk(QApplication.activeWindow() is dlg, "C 지운 뒤에도 명함 OCR 관리 창이 활성(명함찾기 창이 앞으로 오지 않음)",
        str(QApplication.activeWindow().windowTitle() if QApplication.activeWindow() else None))
    st = S.BizcardStore(db)
    ents = [e for e in H.entries(st, time.time() - 600, time.time() + 5) if e.get("newcard")]
    chk([e["name"] for e in ents] == ["가짜010"], "B 적용 전 줄을 지우면 휴지통 뒤 변경 기록에", str([e["name"] for e in ents]))
    st.close()
    last = len(dlg._items) - 1
    (getattr(dlg, "delete_row", None) or (lambda r: dlg.delete_selected(rows=[r], ask=False)))(last)
    pump_until(lambda: len(dlg._items) == last, 15)
    chk(dlg.table.currentRow() == last - 1, "B 마지막 줄을 지우면 앞 줄을 고름", str(dlg.table.currentRow()))
    dlg.raise_()
    dlg.activateWindow()
    pump_until(lambda: QApplication.activeWindow() is dlg, 3)
    n1 = len(dlg._items)
    dlg.delete_selected(rows=[0], ask=False)                    # [삭제] 단추·Delete 와 같은 길
    pump_until(lambda: False, 0.5)
    chk(len(dlg._items) == n1 - 1 and QApplication.activeWindow() is dlg, "C [삭제] 길로 지운 뒤에도 명함 OCR 관리 창이 활성",
        str(QApplication.activeWindow().windowTitle() if QApplication.activeWindow() else None))

    print("\n=== D 정리가 걸린 대표 줄을 [적용] 전에 지우면 숨긴 줄도 변경 기록에 ===")
    dlg.check_new_dupes(manual=True)
    pump_until(lambda: dlg.newdupe_dlg is not None and dlg.newdupe_dlg.isVisible(), 30)
    nd = dlg.newdupe_dlg
    g57 = next(gi for gi, g in enumerate(nd.groups) if g["cards"][0]["name"] == "가짜057")
    for gi in range(len(nd.groups)):
        nd.set_action(gi, "merge" if gi == g57 else "keep")
    nd.confirm(ask=False)
    pump_until(lambda: not nd.isVisible(), 5)
    rk = next(r for r, it in enumerate(dlg._items) if os.path.basename(it.front) == "가짜057.jpg")
    chk(not any(os.path.basename(it.front) == "가짜057_또.jpg" for it in dlg._items), "D 합친 줄은 표에서 빠짐")
    dlg.delete_selected(rows=[rk], ask=False)
    st = S.BizcardStore(db)
    ents = [e for e in H.entries(st, time.time() - 600, time.time() + 5) if e.get("newcard") and e["name"] == "가짜057"]
    st.close()
    chk(len(ents) == 2 and not (F / "가짜057_또.jpg").exists(), "D 대표 줄과 숨긴 줄 둘 다 변경 기록에(숨긴 원본도 휴지통)",
        str([(e["name"], sorted(e["srcs"])) for e in ents]))
    dlg.close()
    other.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
