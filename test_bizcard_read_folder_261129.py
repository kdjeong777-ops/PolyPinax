# -*- coding: utf-8 -*-
"""새 명단 입력 [명함 사진으로 입력] — 폴더째·이미 읽은 명함 빼기 (명함찾기 SOT §5.24.1 '명함 사진으로 입력', 261129-4) — 가짜 그림·임시 폴더만.

A 폴더째 — 하위 폴더에도 있으면 묻고(예 → 함께), 그림·PDF 모두, 명함 폴더 원천과 내용이 같은 사진은 뺌(이름이 달라도)
B 들인 지문을 명함 DB 에 적어 둠 — 같은 폴더를 다시 넣으면 모두 빼고 창은 닫지 않음(새로 넣을 것 없음 알림)
C 하위 폴더를 묻는 물음에 '아니요' 면 그 폴더 바로 안의 것만
D 파일 고르기 길도 같은 지문으로 뺌 · 메뉴 이름(새 명단 입력·명함 사진으로 입력)
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_rfolder_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_rfolder_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
ANS = {"q": QMessageBox.StandardButton.Yes}
infos = []
QMessageBox.question = staticmethod(lambda *a, **k: ANS["q"])
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump_until(fn, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not fn():
        app.processEvents()
        time.sleep(0.02)
    return fn()


def jpg(path, color):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (300, 180), color).save(path, "JPEG", quality=90)
    return str(path)


try:
    from viewer.bizcard import store as S
    from viewer.widgets.bizcard_new_dialog import NewCardDialog, READ_SIGS_KEY
    cards = TMP / "cards"
    cards.mkdir()
    db = TMP / "local" / "bizcard.db"
    S.BizcardStore(db).close()
    src = TMP / "scan"
    a = jpg(src / "가짜_a.jpg", (250, 250, 250))
    jpg(src / "가짜_b.jpg", (200, 220, 240))
    import fitz
    pdoc = fitz.open()
    pdoc.new_page(width=252, height=144).insert_text((20, 40), "FAKE CARD")
    (src / "sub").mkdir()
    pdoc.save(str(src / "sub" / "가짜_c.pdf"))
    shutil.copy(a, cards / "이미읽음_다른이름.jpg")                  # 명함 폴더에 같은 내용(이름은 다름) — 이미 읽은 명함

    print("=== A 폴더째 + 하위 폴더 물음(예) ===")
    dlg = NewCardDialog(None, db=db, folder=str(cards))
    chk(dlg.windowTitle() == "새 명단 입력" and dlg.btn_read.text() == "명함 사진으로 입력", "D 창 이름 '새 명단 입력'·단추 '명함 사진으로 입력'",
        "%s %s" % (dlg.windowTitle(), dlg.btn_read.text()))
    ANS["q"] = QMessageBox.StandardButton.Yes
    chk(dlg.pick_read_folder(str(src)) is True, "A 폴더째 시작")
    pump_until(lambda: not dlg.busy)
    names = sorted(os.path.basename(p) for p in dlg.read_files)
    chk(names == ["가짜_b.jpg", "가짜_c.pdf"] and dlg.read_skipped == 1, "A 하위 폴더 PDF 까지, 이미 읽은 사진(내용 같음)은 뺌", "%s %s" % (names, dlg.read_skipped))
    chk(all(os.path.exists(cards / n) for n in names), "A 명함 폴더 맨 위에 복사")
    chk(any("뺐습니다" in t for t in infos), "A 뺀 수를 알림", str(infos))
    st = S.BizcardStore(db)
    chk(len(st.meta_get(READ_SIGS_KEY, []) or []) == 2, "B 들인 지문 둘을 명함 DB 에", str(st.meta_get(READ_SIGS_KEY, [])))
    st.close()

    print("\n=== B 같은 폴더 다시 — 모두 뺌 ===")
    for n in names:                                                   # 정리본으로 옮겨져 명함 폴더 맨 위에 없어도(지문 기록으로)
        os.remove(cards / n)
    infos.clear()
    dlg2 = NewCardDialog(None, db=db, folder=str(cards))
    dlg2.pick_read_folder(str(src), sub=True)
    pump_until(lambda: not dlg2.busy)
    chk(not dlg2.read_files and dlg2.read_skipped == 3 and dlg2.result() == 0, "B 모두 이미 읽음 — 넣지 않고 창은 열린 채", "%s %s" % (dlg2.read_files, dlg2.read_skipped))
    chk(any("이미 읽은 명함" in t for t in infos), "B '새로 넣을 것 없음' 알림", str(infos))

    print("\n=== C 하위 폴더 물음(아니요) ===")
    src2 = TMP / "scan2"
    jpg(src2 / "가짜_d.jpg", (10, 120, 60))
    jpg(src2 / "deep" / "가짜_e.jpg", (90, 20, 160))
    ANS["q"] = QMessageBox.StandardButton.No
    dlg3 = NewCardDialog(None, db=db, folder=str(cards))
    dlg3.pick_read_folder(str(src2))
    pump_until(lambda: not dlg3.busy)
    chk(sorted(os.path.basename(p) for p in dlg3.read_files) == ["가짜_d.jpg"], "C '아니요' 면 그 폴더 바로 안의 것만", str(dlg3.read_files))

    print("\n=== D 파일 고르기 길도 같은 지문 ===")
    dlg4 = NewCardDialog(None, db=db, folder=str(cards))
    dlg4.read_photos([str(src / "가짜_b.jpg"), str(src2 / "deep" / "가짜_e.jpg")])
    pump_until(lambda: not dlg4.busy)
    chk([os.path.basename(p) for p in dlg4.read_files] == ["가짜_e.jpg"] and dlg4.read_skipped == 1, "D 고른 파일도 이미 읽은 것은 뺌",
        "%s %s" % (dlg4.read_files, dlg4.read_skipped))
    print("\n=== E 고른 폴더 기억 — 다음엔 거기서 열림, 없어졌으면 기본 위치 ===")
    from PyQt6.QtWidgets import QFileDialog
    starts = []
    ret = {"dir": str(src2), "files": []}
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: (starts.append(a[2] if len(a) > 2 else ""), ret["dir"])[1])
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (starts.append(a[2] if len(a) > 2 else ""), (ret["files"], ""))[1])
    ANS["q"] = QMessageBox.StandardButton.No
    d5 = NewCardDialog(None, db=db, folder=str(cards))
    d5.pick_read_folder()                                             # 실제 길 — 고르기 창(가짜)이 src2 를 돌려줌
    pump_until(lambda: not d5.busy)
    d6 = NewCardDialog(None, db=db, folder=str(cards))
    ret["dir"] = ""
    d6.pick_read_folder()
    d6.pick_read()
    chk(starts[-2:] == [os.path.abspath(str(src2))] * 2, "E 다음에 누르면 폴더째·파일 고르기 모두 지난 폴더에서 열림", str(starts))
    ret["files"] = [str(src / "가짜_b.jpg")]
    d6.pick_read()                                                    # 파일 고르기로 고른 폴더도 기억
    pump_until(lambda: not d6.busy)
    shutil.rmtree(src)
    d7 = NewCardDialog(None, db=db, folder=str(cards))
    ret["files"] = []
    d7.pick_read()
    chk(starts[-1] == "", "E 기억한 폴더가 없어졌으면 기본 위치(빈 시작 폴더)", str(starts[-2:]))
    st = S.BizcardStore(db)
    chk(st.meta_get("photo_in_dir", "") == os.path.abspath(str(src)), "E 명함 DB meta photo_in_dir 에 기억", st.meta_get("photo_in_dir", ""))
    st.close()
    print("\n=== H HEIC — 폴더째·명함 폴더 훑기에서 받아 JPG 로(261129-6) ===")
    from viewer import photo_io
    if not photo_io.heif_ready():
        print("SKIP - HEIC 해독기(pi-heif)가 없음")
    else:
        import base64, re as _re
        _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_photo_heic_261104.py"), encoding="utf-8").read()
        HEIC = base64.b64decode(_re.search(r'HEIC_B64 = "([^"]+)"', _src).group(1))   # 합성 HEIC 64×48·EXIF 방향 6(업무 사진 아님)
        hs = TMP / "heicsrc"
        hs.mkdir()
        (hs / "가짜_아이폰.heic").write_bytes(HEIC)
        (hs / "IMG_0002.JPG").write_bytes(HEIC + b"\0")                 # .JPG 이름의 HEIC(내용 지문은 다르게)
        from viewer.widgets import bizcard_new_dialog as ND
        d8 = NewCardDialog(None, db=db, folder=str(cards))
        chk(d8.pick_read_folder(str(hs), sub=False) is True, "H HEIC 만 든 폴더도 '사진·PDF 없음' 이 아님")
        pump_until(lambda: not d8.busy)
        got = [os.path.basename(p) for p in d8.read_files]
        sizes = []
        for p in d8.read_files:
            with Image.open(p) as im:
                sizes.append((im.format, im.size))
        chk(sorted(got) == ["IMG_0002.jpg", "가짜_아이폰.jpg"] and all(s == ("JPEG", (48, 64)) for s in sizes),
            "H 명함 폴더에 JPG 로 바꿔 넣음(방향 반영 48×64, .JPG 이름의 HEIC 도)", "%s %s" % (got, sizes))
        from viewer.bizcard import importer as IM
        cf = TMP / "cards_heic"
        cf.mkdir()
        (cf / "가짜_폴더안.heic").write_bytes(HEIC)
        items = IM.scan_folder(str(cf))
        chk(len(items) == 1 and items[0].front.endswith(".heic"), "H 명함 폴더 훑기가 HEIC 를 원천으로 받음", str([i.front for i in items]))
        rp = IM.readable(items[0].front)
        with Image.open(rp) as im:
            ok = (im.format, im.size) == ("JPEG", (48, 64))
        chk(ok and os.path.exists(items[0].front) and rp != items[0].front, "H 읽기 전 HEIC → 로컬 캐시 JPG(원본 그대로)", rp)
        IM.prune_heic(str(cf))
        kept = os.path.exists(rp)
        os.remove(items[0].front)                                     # 명함을 지워 원천이 없어지면
        IM.prune_heic(str(cf))
        chk(kept and not os.path.exists(rp), "H HEIC 캐시 JPG 는 쓰는 동안 남고, 원천이 없어지면 지움(개인정보)")
        real_ready = photo_io.heif_ready
        try:
            photo_io.heif_ready = lambda: False                        # 해독기 없는 PC
            try:
                IM.readable(items[0].front)
                raised = False
            except IM.HeifUnavailable:
                raised = True
            chk(raised, "H 해독기가 없으면 HeifUnavailable — '사진 없음' 이 아니라 까닭")
            warns = []
            QMessageBox.warning = staticmethod(lambda *a, **k: warns.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok)
            (hs / "새가짜.heic").write_bytes(HEIC + b"\0\0")
            d9 = NewCardDialog(None, db=db, folder=str(cards))
            d9.read_photos([str(hs / "새가짜.heic")])
            pump_until(lambda: not d9.busy)
            chk(d9.read_heif_bad == 1 and any("HEIC" in w for w in warns), "H 해독기 없으면 넣지 않고 'HEIC 를 열 수 없음' 알림", str(warns))
        finally:
            photo_io.heif_ready = real_ready
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
