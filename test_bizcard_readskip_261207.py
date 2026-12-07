# -*- coding: utf-8 -*-
"""새 명함 추가 — '이미 읽은 명함' = 등록까지 마친 것 (명함 SOT §5.36 '1 입력', D39, 261207-36).
가짜 그림·임시 명함 폴더·임시 명함 DB·시험 프로필만(명함 SOT §2.1 — 실제 명함 값 없음).

사용자 원문(요지): "새 명함 추가 때 이미 읽은 명함 빼기가 인식만 하고 등록까지 마치지 않고 그만둔 것도 빼고 있음 → 등록까지 끝난 것만 다시 읽지 않게"
결정: 남은 미등록 복사본은 다시 쓴다(새로 복사하지 않음) · 옛 기록(meta `photo_in_sigs`)은 미등록 복사본과 같은 지문만 빼지 않음.

A 미등록 복사본(명함 폴더 맨 위에 남음, meta 에도 지문) — 다시 고르면 빼지 않고 그 복사본을 그대로 목록에(새 ' (2)' 복사 없음)
B 등록된 원천(DB `cards.src_key`)과 같은 사진 — 뺌 · `pdf` 하위 원본 PDF 로 등록된 것(src_pdf)도 뺌
C meta 에만 있는 지문(복사본까지 지워짐) — 그대로 뺌(옛 기록 유지)
D 새 사진 — 복사
E 새 명단 입력 창 길(registered 없음) — 종전 그대로(맨 위 파일이면 뺌)
F 단계 창 `copy_in` 이 등록된 원천을 넘긴다(실제 메서드)
수정 전 코드: `CopyWorker` 에 registered 가 없고 `registered_keys` 가 없어 A·B·F 실패.
"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_readskip_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_readskip_"))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pic(path, color):
    Image.new("RGB", (220, 130), color).save(path, quality=95)
    return str(path)


SRC = TMP / "자료"
SRC.mkdir()
FOLD = TMP / "명함"
FOLD.mkdir()
(FOLD / "pdf").mkdir()
db = str(TMP / "bizcard.db")

a = pic(SRC / "가.jpg", (200, 10, 10))          # 미등록 복사본이 남은 것
b = pic(SRC / "나.jpg", (10, 200, 10))          # 등록된 것
c = pic(SRC / "다.jpg", (10, 10, 200))          # meta 에만(복사본 지워짐)
d = pic(SRC / "라.jpg", (120, 120, 0))          # 새 것
shutil.copy2(a, FOLD / "가.jpg")
shutil.copy2(b, FOLD / "나.jpg")
import fitz
pd = fitz.open()
pd.new_page(width=255, height=150)
pd.save(str(FOLD / "pdf" / "마.pdf"))
pd.close()
e = str(SRC / "마.pdf")
shutil.copy2(FOLD / "pdf" / "마.pdf", e)

from viewer.widgets import bizcard_new_dialog as ND
from viewer.bizcard import store as S
st = S.BizcardStore(db)
st.upsert({"front": str(TMP / "정리" / "가짜_상사.jpg"), "src_key": str(FOLD / "나.jpg"), "name": "가짜하나"})
st.upsert({"front": str(TMP / "정리" / "가짜_둘.jpg"), "src_key": str(FOLD / "pdf" / "마.pdf"),
           "src_pdf": str(FOLD / "pdf" / "마.pdf"), "name": "가짜둘"})
st.con.commit()
st.close()
meta = [ND.file_sig(a), ND.file_sig(c)]          # 종전 새 명단 입력 창이 복사 때 적은 지문(가)·정리 뒤 지운 것(다)


def run(files, registered):
    got = {}
    kw = {} if registered is None else {"registered": registered}
    w = ND.CopyWorker(files, str(FOLD), meta, **kw)
    w.done.connect(lambda out, bad, skipped, sigs, heif: got.update(out=out, bad=bad, skipped=skipped, sigs=sigs))
    w.run()
    return got


reg = set()
try:
    reg = ND.registered_keys(db)
except Exception as ex:
    chk(False, "registered_keys 있음", repr(ex))
chk(os.path.normcase(str(FOLD / "나.jpg")) in reg and os.path.normcase(str(FOLD / "pdf" / "마.pdf")) in reg,
    "등록된 원천 = cards.src_key·src_pdf", str(len(reg)))

before = sorted(os.listdir(FOLD))
try:
    g = run([a, b, c, d, e], reg)
except TypeError as ex:
    g = {}
    chk(False, "CopyWorker(registered=…)", repr(ex))
out = [os.path.normcase(p) for p in g.get("out", [])]
chk(os.path.normcase(str(FOLD / "가.jpg")) in out, "A 미등록 복사본은 빼지 않고 그 자리를 목록에", str(g))
chk(not (FOLD / "가 (2).jpg").exists(), "A 새로 복사하지 않음(' (2)' 없음)", str(sorted(os.listdir(FOLD))))
chk(ND.file_sig(a) in g.get("sigs", []), "A 지문은 [적용] 때 적게 sigs 에")
chk(not any("나" in os.path.basename(p) for p in out), "B 등록된 원천과 같은 사진은 뺌", str(g.get("out")))
chk(not any(p.endswith(".pdf") for p in out), "B pdf 하위 원본 PDF 로 등록된 것도 뺌", str(g.get("out")))
chk(not any("다" in os.path.basename(p) for p in out), "C meta 에만 있는 지문은 그대로 뺌")
chk(os.path.normcase(str(FOLD / "라.jpg")) in out and (FOLD / "라.jpg").exists(), "D 새 사진은 복사", str(sorted(os.listdir(FOLD))))
chk(g.get("skipped") == 3, "뺀 수 = 나·다·마 3", str(g.get("skipped")))

(FOLD / "라.jpg").unlink()
g0 = run([a, d], None)                           # 새 명단 입력 창 길 — 종전대로
chk(g0.get("skipped") == 1 and len(g0.get("out", [])) == 1 and "라" in os.path.basename(g0["out"][0]),
    "E registered 없음 = 종전(맨 위 파일이면 뺌)", str(g0))

from viewer.widgets.bizcard_add_wizard import CardAddWizard
seen_kw = {}


class FakeW:
    def __init__(self, *a, **k):
        seen_kw.update(k)

        class _Sig:
            def connect(self, f):
                pass
        self.done = _Sig()


class Host:
    busy, _folder, _db = False, str(FOLD), db

    def _set_busy(self, on):
        self.busy = on

    def _run(self, w):
        pass

    _copied = None


orig = ND.CopyWorker
ND.CopyWorker = FakeW
try:
    CardAddWizard.copy_in(Host(), [d])
finally:
    ND.CopyWorker = orig
chk(seen_kw.get("registered") == reg, "F 단계 창 copy_in 이 등록된 원천을 넘김", str(seen_kw.keys()))

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails), flush=True)
os._exit(1 if fails else 0)
