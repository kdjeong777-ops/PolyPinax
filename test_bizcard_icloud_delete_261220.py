# -*- coding: utf-8 -*-
"""명함 창의 사진 지우기·명함 폴더 이전에도 iCloud 경고 (명함 SOT §5.20·§5.12, 사진 보기 SOT §4.25.2, 261211-230).

★ 가짜 명함만(실제 명함 값·경로 금지). 실제 iCloud 폴더는 쓰지 않는다 — 시험 폴더를 동기화 루트로 친다.
A. 명함찾기 목록 지우기 — 실제 단추: Enter·Esc·[취소] 로는 파일·명단 그대로, [iCloud 에서도 지우기] 는 휴지통, 장수·섞임, 'PC 공간만 비우기' 는 없음
B. 사진창 인물 사진 · 중복 검토 '명함 사진 삭제'(원본 스캔까지 센다) · 전체 명단 관리 '명함 사진 삭제'
C. 명함 OCR 관리 [삭제] · 새 명함 추가 1단계 [빼기]·닫을 때 걷기
D. iCloud 가 아니면 종전 창 · 사진 없는 명단만 지우면 경고 없음
E. 명함 폴더 이전 — iCloud 밖으로 나가면 경고, 폴더 이름 바꾸기가 아니라 파일마다 다 쓴 뒤에
수정 전 코드로는 A·B 가 실패한다(종전 확인 창만 뜬다 — 그 뒤는 `picture_files` 가 없어 멈춘다).
"""
import os, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_icloud_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_icloud_"))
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
    from viewer.bizcard import people as P, store as S, relocate as RL
    from viewer.widgets import bizcard_find_dialog as FD, bizcard_dupe_dialog as DD, bizcard_import_dialog as ID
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
    plain = TMP / "plain"; plain.mkdir()
    A, B, C, D = (card("가짜" + x, i) for i, x in enumerate("가나다라", 1))
    E = card("가짜마", 5, base=plain)
    F = card("가짜바", 6, scan=plain)                       # 원본 스캔만 iCloud 밖 — 섞임
    nopic = st.upsert({"front": "contact:" + "0" * 32, "back": "", "src_key": "", "name": "가짜사", "company": "", "phones": [("cell", "010-0000-0007")]})
    st.close()
    fd = FD.BizcardFindDialog(None, db=db)
    fd._bz_folder = str(cards)
    fd.show()
    pump(lambda: fd.table.rowCount() >= 7)
    get = lambda cid: P.card_by_id(fd._store(), cid)

    # ── A ──
    for how, nm in ((Qt.Key.Key_Return, "Enter"), (Qt.Key.Key_Escape, "Esc"), ("취소", "[취소]")):
        answer(how)
        fd.delete_cards([get(A[0])]); pump()
        chk(seen == ["icloudDeleteAsk"] and not olds and A[1].exists() and A[2].exists() and get(A[0]) is not None and not list(trash.iterdir()),
            "A %s 로는 파일도 명단도 그대로" % nm, (seen, olds))
    t = box.get("text", "")
    chk("모두 iCloud 사진입니다" in t and "아이폰과 iCloud 에서도 지워집니다" in t and "30일 안에" in t and "PC 공간만" not in t and "명함 1장" in t, "A 경고 글(비우기 얘기 없음)", t)
    chk(set(box.get("buttons", [])) == {GO, "취소"} and box.get("default") == "취소", "A 단추 둘, 기본 [취소]", box)
    answer(GO)
    fd.delete_cards([get(A[0])]); pump()
    chk(not A[1].exists() and not A[2].exists() and not A[3].exists() and get(A[0]) is None and len(list(trash.iterdir())) == 4, "A 지우기 — 휴지통·명단", seen)
    answer("취소")
    fd.delete_cards([get(F[0])]); pump()
    chk("3개는 iCloud 사진입니다" in box.get("text", "") and "나머지 1개" in box.get("text", ""), "A 섞이면 각각 몇 개", box)

    # ── B ──
    fd._load(get(B[0])); pump()
    ph = P.person_photos(fd._photo_front(get(B[0])))
    answer("취소")
    n = fd.delete_photos(ph); pump()
    chk(seen == ["icloudDeleteAsk"] and n == 0 and len(ph) == 1 and os.path.exists(ph[0]), "B 사진창 인물 사진 — 취소", (seen, olds, ph))
    answer(GO)
    fd.delete_photos(ph); pump()
    chk(not os.path.exists(ph[0]), "B 사진창 인물 사진 — 지움")
    want = {"v": ["front", "back"]}
    DD.PicturePickDialog.exec = lambda self: DD.QDialog.DialogCode.Accepted
    DD.PicturePickDialog.picks = lambda self: list(want["v"])
    dd = fd.open_dupes(exec_=False); pump(lambda: not dd.working)
    answer("취소")
    ok = dd.delete_pictures(B[0]); pump()
    chk(seen == ["icloudDeleteAsk"] and not ok and B[1].exists() and B[2].exists() and B[3].exists(), "B 중복 검토 명함 사진 삭제 — 취소", (seen, olds))
    calls = []
    _tp, ID.trash_paths = ID.trash_paths, lambda p, mw, t: (calls.append(sorted(map(str, t))), _tp(p, mw, t))[1]
    counted = sorted(os.path.normcase(x) for x in fd.picture_files(get(B[0]), ["front", "back"]))
    answer(GO)
    ok = dd.delete_pictures(B[0]); pump()
    chk(ok and not B[1].exists() and not B[2].exists() and not B[3].exists() and calls and sorted(os.path.normcase(x) for c in calls for x in c) == counted and len(counted) == 3,
        "B 센 파일 = 실제로 지운 파일(원본 스캔까지)", (counted, calls))
    ID.trash_paths = _tp
    dd.close()
    cls = next(v for k, v in vars(RD).items() if isinstance(v, type) and hasattr(v, "delete_picks"))
    ros = QWidget()
    ros.fd, ros._record, ros._after = fd, (lambda ids, fn: fn()), (lambda: None)
    answer("취소")
    ok = cls.delete_picks(ros, get(C[0]), ["back"]); pump()
    chk(seen == ["icloudDeleteAsk"] and not ok and C[3].exists() and "모두 iCloud" in box["text"], "B 전체 명단 관리 명함 사진 삭제 — 취소", (seen, olds))

    # ── C ──
    ID.BizcardImportDialog._start = lambda self, *a, **k: None
    dg = ID.BizcardImportDialog(str(cards), fd, db=db, mw=None)
    dg.show(); pump()
    r = next((i for i, it in enumerate(dg._items) if os.path.normcase(str(it.front)) == os.path.normcase(str(D[1]))), None)
    answer("취소")
    n = dg.delete_selected(rows=[r]) if r is not None else -1; pump()
    chk(seen == ["icloudDeleteAsk"] and n == 0 and D[1].exists() and D[2].exists() and get(D[0]) is not None, "C 명함 OCR 관리 [삭제] — 취소", (seen, olds, r))
    answer(GO)
    n = dg.delete_selected(rows=[r]) if r is not None else -1; pump()
    chk(n == 1 and not D[1].exists() and not D[2].exists(), "C 명함 OCR 관리 [삭제] — 지움", n)
    dg.close(); pump()
    wz = AW.CardAddWizard(fd)
    wz.show(); pump()
    new = [cards / "새1.jpg", cards / "새2.jpg"]
    for p in new:
        Image.new("RGB", (340, 200), "white").save(p)
    wz.files = [str(p) for p in new]
    wz._fill_input()
    wz.lst_in.item(wz.lst_in.count() - 1).setSelected(True)
    answer("취소")
    n = wz.remove_selected(); pump()
    chk(seen == ["icloudDeleteAsk"] and n == 0 and new[1].exists() and len(wz.files) == 2, "C 새 명함 추가 [빼기] — 취소", (seen, n))
    answer(GO)
    n = wz.remove_selected(); pump()
    chk(n == 1 and not new[1].exists() and new[0].exists(), "C 새 명함 추가 [빼기] — 지움", n)
    answer(Qt.Key.Key_Return)
    wz.close(); pump()
    chk(seen == ["icloudDeleteAsk"] and not olds and new[0].exists(), "C 닫을 때 걷기 — 기본은 그대로 둔다", (seen, olds))

    # ── D ──
    answer("취소")
    fd.delete_cards([get(E[0])]); pump()
    chk(not seen and len(olds) == 1 and "iCloud" not in olds[0] and E[1].exists(), "D iCloud 가 아니면 종전 창", (seen, olds))
    ans["v"] = QMessageBox.StandardButton.Yes
    answer("취소")
    fd.delete_cards([get(nopic)]); pump()
    chk(not seen and len(olds) == 1 and get(nopic) is None, "D 사진 없는 명단만 지우면 경고 없음", (seen, olds))
    fd.close(); pump()

    # ── E ──
    from viewer.app import MainWindow
    from types import SimpleNamespace
    dst = TMP / "옮긴 곳"
    files = sorted(str(p.relative_to(cards)) for p in cards.rglob("*") if p.is_file())

    def run_job(job, title, **k):
        job(lambda *a: True)
        return {"ok": True, "err": None, "cancelled": False}
    bt = SimpleNamespace(_tags=None, _after_move=lambda *a: None, _sync_after_transfer=lambda *a: None, filesRelocated=SimpleNamespace(emit=lambda *a: None), tree=None)

    class Host(QWidget):
        def __getattr__(self, n):
            if n == "bookmark_tree":
                return bt
            if n == "_run_merge_job":
                return run_job
            return lambda *a, **k: None
    host = Host()
    ren, _rn = [], os.rename
    os.rename = lambda a, b, *k, **kw: (ren.append(str(a)), _rn(a, b, *k, **kw))[1]
    answer(Qt.Key.Key_Return)
    MainWindow._bizcard_relocate(host, str(cards), str(dst)); pump()
    chk(seen == ["icloudMoveAsk"] and cards.is_dir() and not dst.exists(), "E 명함 폴더 이전 — 기본은 취소", (seen, olds))
    chk("옮기면 아이폰과 iCloud 에서는 지워지고" in box.get("text", "") and "대신 복사" not in box.get("text", "x대신 복사"), "E 경고 글", box)
    answer("옮기기")
    try:
        MainWindow._bizcard_relocate(host, str(cards), str(dst))
    except Exception as e:                                          # 옮긴 뒤 화면 쪽 흉내가 모자란 것은 보지 않는다
        print("   (뒤처리 흉내: %s)" % type(e).__name__)
    pump()
    os.rename = _rn
    got = sorted(str(p.relative_to(dst)) for p in dst.rglob("*") if p.is_file()) if dst.exists() else []
    chk(got == files and files and not any(p.is_file() for p in cards.rglob("*")) and str(cards) not in ren, "E 파일마다 다 쓴 뒤에 옮김(폴더 이름 바꾸기 아님)", (ren, len(got), len(files)))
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
