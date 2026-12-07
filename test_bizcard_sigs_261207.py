# -*- coding: utf-8 -*-
"""새 명함 추가 단계 창 — [적용] 때 등록된 원천의 지문만 적는다 (명함 SOT §5.36 '1 입력', D39, 261207-39).
가짜 그림·임시 명함 폴더·임시 명함 DB·시험 프로필만(명함 SOT §2.1 — 실제 명함 값 없음).

결함: 단계 창이 복사한 모든 지문을 `sigs` 에 모아 [적용] 때 모두 meta `photo_in_sigs` 에 적었다 —
1단계 [빼기]·2단계 체크 끔(명함 아님 → 휴지통)·3-1 [삭제] 로 명함이 등록되지 않은 사진도 '이미 읽은 명함' 이 되어
다음에 다시 넣으면 빠졌다(D39 '이미 읽은 명함 = 등록까지 마친 것' 과 어긋남).

A 1단계 [빼기](실제 `remove_selected`)한 사진의 지문은 적지 않음
B 2단계 체크를 끈 사진(명함 조각 없음 — [적용] 뒤 휴지통)의 지문은 적지 않음
C 3-1 [삭제](실제 `delete_card`)로 명함이 하나도 남지 않은 사진의 지문은 적지 않음
D 명함이 등록된 사진·PDF 의 지문은 적음 · 다음에 다시 넣으면 뺌(실제 `CopyWorker`), A·B·C 는 다시 넣을 수 있음
수정 전 코드: [적용](실제 `_apply`)이 모든 지문을 적어 A·B·C·D 의 '다시 넣을 수 있음' 실패.
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_sigs_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_sigs_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
INFOS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
for _nm in ("information", "warning"):
    setattr(QMessageBox, _nm, staticmethod(lambda *a, **k: (INFOS.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1]))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=lambda: False, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def pic(path, color):
    Image.new("RGB", (220, 130), color).save(path, quality=95)
    return str(path)


SRC = TMP / "자료"
SRC.mkdir()
FOLD = TMP / "명함"
FOLD.mkdir()
db = TMP / "local" / "bizcard.db"
keep = pic(SRC / "등록.jpg", (200, 10, 10))       # 명함이 등록되는 사진
rem = pic(SRC / "뺌.jpg", (10, 200, 10))          # A 1단계 [빼기]
off = pic(SRC / "끔.jpg", (10, 10, 200))          # B 2단계 체크 끔
dele = pic(SRC / "삭제.jpg", (120, 120, 0))       # C 3-1 [삭제]
import fitz
pd = fitz.open()
pd.new_page(width=255, height=150)
pdf = str(SRC / "등록.pdf")
pd.save(pdf)
pd.close()

from viewer.bizcard import store as S, face_thumb as FT
FT._no_detector = True
S.BizcardStore(db).close()
from viewer.widgets import bizcard_new_dialog as ND
from viewer.widgets import bizcard_find_dialog as FD
from viewer.widgets import bizcard_add_wizard as AW


class Host:
    def __init__(self):
        self._thread_keep = []


host = Host()
fd = FD.BizcardFindDialog(None, db=db, host=host)
host.find_dlg = fd
fd._bz_folder = str(FOLD)
w = AW.CardAddWizard(fd)
SIG = {k: ND.file_sig(v) for k, v in (("keep", keep), ("rem", rem), ("off", off), ("dele", dele), ("pdf", pdf))}

try:
    chk(w.copy_in([keep, rem, off, dele, pdf]) and pump(lambda: not w.busy and len(w.files) == 5, 20), "준비 — 다섯 개 복사(실제 CopyWorker)",
        str(len(w.files)))
    cp = {os.path.splitext(os.path.basename(p))[0] + os.path.splitext(p)[1]: p for p in w.files}
    # A — 1단계 [빼기]
    w.lst_in.clearSelection()
    for r in range(w.lst_in.count()):
        if os.path.basename(w.lst_in.item(r).data(AW.ROLE)[1]) == "뺌.jpg":
            w.lst_in.item(r).setSelected(True)
    chk(w.remove_selected() == 1 and not os.path.exists(cp["뺌.jpg"]), "A 1단계 [빼기] — 복사본 휴지통")
    # 2단계·3-1 상태(분석·자르기는 다른 검사가 본다 — 여기서는 그 결과만): 등록·삭제 사진은 명함 조각 하나씩, 끔 사진은 체크 끔
    w.checks = {cp["등록.jpg"]: True, cp["끔.jpg"]: False, cp["삭제.jpg"]: True}
    pieces = {}
    for nm in ("등록.jpg", "삭제.jpg"):
        pieces[nm] = str(FOLD / ("조각_" + nm))
        shutil.copy2(cp[nm], pieces[nm])
        (FOLD / "다중 원본").mkdir(exist_ok=True)       # 자르면 원본은 '다중 원본' 으로(SplitWorker 와 같게)
        shutil.move(cp[nm], str(FOLD / "다중 원본" / nm))
    w.cards = [{"front": pieces["등록.jpg"], "back": "", "src": cp["등록.jpg"], "qi": 0},
               {"front": pieces["삭제.jpg"], "back": "", "src": cp["삭제.jpg"], "qi": 0}]
    w._fill_trim()
    w.lst_cards.setCurrentRow(1)
    chk(w.delete_card() and len(w.cards) == 1 and not os.path.exists(pieces["삭제.jpg"]), "C 3-1 [삭제] — 그 사진의 하나뿐인 명함")

    # [적용] — 확인 표는 가짜(남은 명함·PDF 를 명함 DB 에 등록하는 것만 — 실제 apply_cards 와 같은 src_key·src_pdf)
    class FakeImp:
        _worker, region_busy, _pending, applied, applied_rows = None, False, False, None, []

        def _apply(self):
            st = S.BizcardStore(db)
            for i, c in enumerate(w.cards):
                st.upsert({"front": str(TMP / "정리" / ("가짜_%d.jpg" % i)), "src_key": c["front"], "name": "가짜%d" % i})
            for p in w._pdfs():
                st.upsert({"front": str(TMP / "정리" / "가짜_pdf.jpg"), "src_key": p, "src_pdf": p, "name": "가짜피디에프"})
            st.con.commit()
            st.close()
            self.applied = True

        def batch_ids(self, rows):
            return []
    w.imp = FakeImp()
    w._enter_dupe = lambda: True
    chk(w._apply() and w.applied, "[적용](실제 _apply)")
    got = set(ND.read_sigs(str(db)))
    chk(SIG["rem"] not in got, "A 1단계 [빼기] 한 사진의 지문은 적지 않음")
    chk(SIG["off"] not in got and not os.path.exists(cp["끔.jpg"]), "B 2단계 체크 끈 사진(휴지통)의 지문은 적지 않음")
    chk(SIG["dele"] not in got, "C 3-1 [삭제] 로 명함이 남지 않은 사진의 지문은 적지 않음")
    chk(SIG["keep"] in got and SIG["pdf"] in got, "D 등록된 사진·PDF 의 지문은 적음", str(len(got)))

    # 다음에 다시 넣기(실제 CopyWorker — 단계 창이 쓰는 그대로)
    res = {}
    cw = ND.CopyWorker([keep, rem, off, dele, pdf], str(FOLD), ND.read_sigs(str(db)), registered=ND.registered_keys(str(db)))
    cw.done.connect(lambda out, bad, skipped, sigs, heif: res.update(out=[os.path.basename(p) for p in out], skipped=skipped))
    cw.run()
    names = res.get("out", [])
    chk(res.get("skipped") == 2 and not any(n.startswith("등록") for n in names), "D 다시 넣으면 등록된 사진·PDF 는 뺌", str(res))
    chk(any(n.startswith("뺌") for n in names) and any(n.startswith("끔") for n in names) and any(n.startswith("삭제") for n in names),
        "A·B·C 는 다시 넣을 수 있음", str(res))
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails), flush=True)
os._exit(1 if fails else 0)
