# -*- coding: utf-8 -*-
"""명함 일의 뒤처리로 사진을 지울 때도 iCloud 경고 (명함 SOT §5.20, 261211-233).

★ 가짜 명함만(실제 명함 값·경로 금지). 실제 iCloud 폴더는 쓰지 않는다 — 시험 폴더를 동기화 루트로 친다.
F. 끝난 일의 뒤처리 — [그대로 두기] 면 사진만 남고 일은 이어진다: 중복 검토 '병합 보관' 비우기, 전체 명단 관리 닫기, [적용] 뒤 뺀 원본, '명함 아님' 사진
G. 지우기가 일의 일부 — 시작 전에 묻고 [취소] 면 아무것도 하지 않는다: 병합 되돌리기의 나눈 그림, 다중 명함 나누기, 명함 그림 바꾸기, 새 명함 추가 앞 단계로
H. iCloud 가 아니면 종전처럼 묻지 않는다
수정 전 코드로는 F·G 가 실패한다(묻지 않고 지운다).
"""
import json, os, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from types import SimpleNamespace
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_icloud2_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_icloud2_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
fails, errs, olds = [], [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
ans = {"v": QMessageBox.StandardButton.No}
QMessageBox.question = staticmethod(lambda par, ti, tx, *a, **k: (olds.append(str(tx)), ans["v"])[1])
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0, rest=0.15):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > rest:
            return True
        time.sleep(0.005)
    return False


box, seen, turn = {}, [], [0]


def answer(how):
    """뜬 경고 창을 실제로 누른다 — 단추 글 또는 키."""
    box.clear(); seen.clear(); olds.clear()
    turn[0] += 1
    me = turn[0]

    def hit(k=0):
        w = app.activeModalWidget()
        if me != turn[0]:
            return
        if not isinstance(w, QMessageBox):
            if k < 100:
                QTimer.singleShot(20, lambda: hit(k + 1))
            return
        seen.append(w.objectName())
        box.update(text=w.text(), default=w.defaultButton().text() if w.defaultButton() else "", buttons=[b.text() for b in w.buttons()])
        b = next((b for b in w.buttons() if b.text() == how), None) if isinstance(how, str) else None
        QTest.mouseClick(b, Qt.MouseButton.LeftButton) if b is not None else w.reject() if isinstance(how, str) else QTest.keyClick(w, how)
    QTimer.singleShot(20, hit)


GO = "iCloud 에서도 지우기"
try:
    from viewer import icloud_photos as ic
    from viewer.bizcard import people as P, store as S
    from viewer.widgets import bizcard_find_dialog as FD, bizcard_import_dialog as ID
    from viewer.widgets import bizcard_roster_dialog as RD, bizcard_add_wizard as AW
    import viewer.widgets.bookmark_tree as _btm
    trash = TMP / "trash"; trash.mkdir()
    _btm._trash_fn = lambda: (lambda p: shutil.move(p, str(trash / ("%d_%s" % (time.monotonic_ns(), Path(p).name)))))
    root = TMP / "iCloud Photos"
    cards = root / "명함"
    fold = cards / "정리"
    fold.mkdir(parents=True)
    ic.roots = lambda: [str(root)]
    db = TMP / "local" / "bizcard.db"
    st = S.BizcardStore(db)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)

    def card(name, i, photos=1, base=None, scan=None):
        base = base or cards
        (base / "정리").mkdir(parents=True, exist_ok=True)
        o = (scan or base) / ("%s_scan.jpg" % name)
        f, b = base / "정리" / ("%s_가짜사.jpg" % name), base / "정리" / ("%s_가짜사_뒷면.jpg" % name)
        for p in (o, f, b):
            Image.new("RGB", (340, 200), "white").save(p)
        cid = st.upsert({"front": str(f), "back": str(b), "src_key": str(o), "name": name, "company": "가짜사", "phones": [("cell", "010-0000-%04d" % i)]})
        pf = P.photo_front(P.card_by_id(st, cid), "")
        for _k in range(photos):
            src = TMP / "face.jpg"
            Image.new("RGB", (120, 160), "red").save(src)
            P.save_person_photo(str(src), P.next_photo_path(pf))
        return cid, o, f, b
    A, B, C = (card("가짜" + x, i) for i, x in enumerate("가나다", 1))
    st.close()
    fd = FD.BizcardFindDialog(None, db=db)
    fd._bz_folder = str(cards)
    fd.show()
    pump(lambda: fd.table.rowCount() >= 3)
    get = lambda cid: P.card_by_id(fd._store(), cid)
    hold = cards / P.HOLD_DIR
    KEEP = "그대로 두기"
    asked = lambda no: seen == ["icloudDeleteAsk"] and set(box["buttons"]) == {GO, no} and box["default"] == no and "아이폰과 iCloud 에서도" in box["text"]

    def pic(p, color="blue"):
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (340, 200), color).save(p)
        return Path(p)

    # ── F ──
    dd = fd.open_dupes(exec_=False); pump(lambda: not dd.working)

    def log(moves=(), made=()):
        dd.log_path.write_text(json.dumps({"moves": [[str(a), str(b)] for a, b in moves], "made": [str(x) for x in made]}), encoding="utf-8")
        shutil.copy(db, dd.bak)
    h = pic(hold / "옛1.jpg"); log([(cards / "옛1.jpg", h)])
    answer(Qt.Key.Key_Return)
    dd._drop_old_hold(); pump()
    chk(asked(KEEP) and h.exists() and not dd.log_path.exists() and "'병합 보관' 폴더에 남습니다" in box["text"], "F 병합 보관 비우기 — 기본은 그대로 두기", (seen, box))
    log([(cards / "옛1.jpg", h)])
    answer(GO)
    dd._drop_old_hold(); pump()
    chk(asked(KEEP) and not h.exists(), "F 병합 보관 비우기 — 지움", seen)

    h = pic(hold / "옛2.jpg")
    for how, nm, left in ((Qt.Key.Key_Escape, "Esc", True), (GO, "지우기", False)):
        ros = RD.RosterDialog(fd); ros.show(); pump()
        ros.undo_stack.append({"moves": [(str(cards / "옛2.jpg"), str(h))], "before": {}, "after": {}})
        answer(how)
        ros.close(); pump()
        chk(asked(KEEP) and h.exists() == left and not ros.isVisible(), "F 전체 명단 관리 닫기 — %s" % nm, (seen, h.exists()))

    ID.BizcardImportDialog._start = lambda self, *a, **k: None
    dg = ID.BizcardImportDialog(str(cards), fd, db=db, mw=None)
    dg.show(); pump()
    it = next(x for x in dg._items if os.path.normcase(str(x.front)) == os.path.normcase(str(A[1])))
    gone = pic(cards / "뺀것.jpg")
    it.edit = {"merged": {"before": {}, "files": [str(gone)], "notes": []}}
    dg._store().con.execute("UPDATE cards SET src_key=? WHERE id=?", (S._key(it.key), A[0])); dg._store().con.commit()
    if dg._store().card_by_src(it.key) is None:
        chk(False, "F 준비 — 적용된 줄")
    answer(KEEP)
    dg._after_merged_apply([{"key": it.key}]); pump()
    chk(asked(KEEP) and gone.exists() and "before" in it.edit["merged"], "F [적용] 뒤 뺀 원본 — 그대로 두면 묶음도 그대로", (seen, it.edit))
    answer(GO)
    dg._after_merged_apply([{"key": it.key}]); pump()
    chk(asked(KEEP) and not gone.exists() and "before" not in it.edit["merged"], "F [적용] 뒤 뺀 원본 — 지움", (seen, it.edit))

    wz = AW.CardAddWizard(fd)
    wz.show(); pump()
    no = pic(cards / "명함아님.jpg")

    class Imp(QWidget):
        _worker, region_busy, _pending, applied_rows = None, False, [], []

        def _apply(self):
            self.applied = 1
    AW.CardAddWizard._enter_dupe = lambda self: True
    AW.CardAddWizard.registered_sigs = lambda self: {}
    for how, left in ((KEEP, True), (GO, False)):
        wz.imp = Imp(); wz.imp.batch_ids = lambda rows: []
        wz.files, wz.checks = [str(no)], {str(no): False}
        answer(how)
        ok = wz._apply(); pump()
        chk(asked(KEEP) and ok and no.exists() == left and (str(no) in wz.files) == left, "F '명함 아님' 사진 — %s" % how, (seen, ok, wz.files))
    wz.imp, wz.applied = None, False

    # ── G ──
    cut = pic(cards / "정리" / "나눈1.jpg")
    log([], [cut])
    answer("취소")
    ok = dd.undo(ask=False); pump()
    chk(asked("취소") and not ok and cut.exists() and dd.log_path.exists(), "G 병합 되돌리기 — 취소면 되돌리지 않음", (seen, ok))
    answer(GO)
    ok = dd.undo(); pump(lambda: not dd.working)
    chk(asked("취소") and not olds and ok and not cut.exists(), "G 병합 되돌리기 — 나눈 그림 지움, 종전 창은 겹치지 않음", (seen, olds, ok))
    dd.close()

    import viewer.workers as WK
    runs, _rt = [], WK.run_in_thread
    WK.run_in_thread = lambda w, keep, *a: runs.append(w)
    dg2 = ID.BizcardImportDialog(str(cards), fd, db=db, mw=None); pump()
    nd = SimpleNamespace(skipped=[], jobs=[(str(B[1]), [])])
    dg2._store().con.execute("UPDATE cards SET src_key=? WHERE id=?", (S._key(str(B[1])), B[0])); dg2._store().con.commit()
    n_after = []
    runs.clear()
    answer("취소")
    dg2._multi_chosen(nd, lambda: n_after.append(1)); pump()
    chk(asked("취소") and not runs and n_after == [1] and not getattr(dg2, "_split_busy", False), "G 다중 명함 나누기 — 취소면 자르지 않음", (seen, runs, n_after))
    answer(GO)
    dg2._multi_chosen(nd, lambda: n_after.append(1)); pump()
    chk(asked("취소") and len(runs) == 1 and n_after == [1], "G 다중 명함 나누기 — 자르기 시작", (seen, runs))
    dg2._split_busy = False

    fd._load(get(C[0])); pump()
    new = pic(TMP / "새그림.jpg", "green")
    fd._ask_card_side = lambda: "front"
    was = C[2].read_bytes()
    runs.clear()
    answer("취소")
    ok = fd.add_card_images([str(new)]); pump()
    chk(asked("취소") and not ok and not runs and C[2].read_bytes() == was and not fd.photo_busy, "G 명함 그림 바꾸기 — 취소면 쓰지 않음", (seen, ok))
    WK.run_in_thread = _rt
    answer(GO)
    ok = fd.add_card_images([str(new)]); pump(lambda: not fd.photo_busy)
    chk(asked("취소") and ok and C[2].exists() and C[2].read_bytes() != was, "G 명함 그림 바꾸기 — 바꿈", (seen, ok))

    piece = pic(cards / "조각1.jpg")
    for how, left in (("취소", True), (GO, False)):
        wz.page = AW.P_TRIM
        wz.cut = {str(cards / "여럿.jpg"): {"orig": "", "quads": [], "pieces": [str(piece)]}}
        answer(how)
        ok = wz.back(AW.P_INPUT); pump(lambda: not wz.busy); pump()
        chk(asked("취소") and ok != left and piece.exists() == left and (wz.page == AW.P_TRIM) == left, "G 앞 단계로 — %s" % how, (seen, ok, wz.page))

    # ── H ──
    ic.roots = lambda: []
    h = pic(hold / "옛3.jpg")
    ros = RD.RosterDialog(fd); ros.show(); pump()
    ros.undo_stack.append({"moves": [(str(cards / "옛3.jpg"), str(h))], "before": {}, "after": {}})
    answer("취소")
    ros.close(); pump()
    chk(not seen and not olds and not h.exists(), "H iCloud 가 아니면 종전처럼 묻지 않고 비움", (seen, olds))
    wz.files, wz.cut = [], {}
    wz.close(); dg.close(); dg2.close(); fd.close(); pump()
    chk(not errs, "예외 없음", errs)
except Exception:
    import traceback
    traceback.print_exc()
    chk(False, "검사 중 예외")
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
