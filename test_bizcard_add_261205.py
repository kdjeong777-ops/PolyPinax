# -*- coding: utf-8 -*-
"""주소록에 사진 추가(종전 '명함에 사진·문서 추가' — D40, 261207-37) — 본 화면 책갈피창·사진 목록 우클릭 → PolyCardex 에서 인물 사진
(명함 SOT §5.33, D33·D37·D40, 261205-12·261207-32·261207-37). 가짜 그림·가짜 PDF·임시 명함 폴더·임시 명함 DB 만(명함 SOT §2.1 — 실제 명함 값 없음).
'새 명함 추가'·'최근'·사람 고르기 정렬은 test_bizcard_add2_261207.py.

사용자 원문(261207-37): "옵션에 '명함에 사진.문서 추가' -> '주소록에 사진 추가'로 수정. 문서는 추가하지 않으며, 사진파일인데, 문서 내용이 포함된 것은 추가할 수 있음"
결정(D40): PDF 받지 않음 · 갈래 확인 표·판정 OCR 없앰 · 문서 드라이브 올리기 지움.

A 메뉴 — 명함 폴더가 정해지면 PDF 책갈피창 파일·폴더 줄(실제 우클릭)·사진 메뉴 tree·strip 에 '주소록에 사진 추가'(도구 묶음 맨 끝 둘째),
  본문·책갈피 줄·명함 폴더 없음엔 없음. 누르면 고른 파일·폴더 모두를 `--bizcard --add <목록 파일>` 로 넘김
B 넘기기 — 목록 파일 읽고 지움 · `--add` 인자 · 단일 실행 통로로 `add <목록 파일>` 이 첫째에 닿음
C 펼치기·판정 — 하위 폴더·받지 않는 파일 수·명함 폴더 하위(정리·다중 원본·pdf) 뺌 · 사진만(PHOTO_EXTS) 펼치기 ·
  (새 명함 추가 단계 창이 쓰는) 갈래 판정: 명함 크기 PDF = 명함 · 글 많은 PDF = 문서 · 글 없는 그림 = 사진 · OCR 판정 명함/서류
D PolyCardex — 그림 파일만(PDF·txt 는 받지 않음) · 확인 표·판정 OCR 없이 바로 사람 고르기(장 수) · 문서 내용이 든 그림도 사진 ·
  인물 사진 JPG · 드라이브 알림 없음 · 넣을 사진이 없으면 알림 · 10장 이상이면 정말 묻기(아니요 = 넣지 않음)
수정 전 코드: 메뉴 줄·`addfiles`·`send_add`·`add_from_viewer` 가 없어 모두 실패.
"""
import os, sys, tempfile, time, subprocess, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_add_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_add_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")      # 명함 DB — 설정 파일은 시험 모드 폴더(qttest, autotag_off 가 확인)
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "주소록에 사진 추가", echo=False)
ADD = "주소록에 사진 추가"                                # 메뉴 이름(D40, 261207-37 — 종전 '명함에 사진·문서 추가')
ASKED, INFO = [], []
ANSWER = {"q": QMessageBox.StandardButton.Yes}


def _question(*a, **k):
    ASKED.append(a[2] if len(a) > 2 else "")
    return ANSWER["q"]


def _info(*a, **k):
    INFO.append(a[2] if len(a) > 2 else "")
    return QMessageBox.StandardButton.Ok
QMessageBox.information = staticmethod(_info)
QMessageBox.question = staticmethod(_question)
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


def finish():
    print("FAILURES: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1 if fails else 0)


# ── 가짜 자료 ──
SRC = TMP / "자료"
(SRC / "하위").mkdir(parents=True)


def card_pdf(p):                                        # 명함 크기(90×50 mm) 한 쪽 — 스캐너 명함 PDF 꼴
    d = fitz.open()
    pg = d.new_page(width=255, height=142)
    pg.insert_text((20, 40), "Hong Gildong", fontsize=14)
    pg.insert_text((20, 70), "010-0000-0001", fontsize=10)
    d.save(str(p)); d.close()


def doc_pdf(p, pages=3):                                # A4 글 문서
    d = fitz.open()
    for k in range(pages):
        pg = d.new_page()
        y = 60
        for ln in range(30):
            pg.insert_text((50, y), "page %d line %d lorem ipsum dolor sit amet consectetur" % (k + 1, ln), fontsize=10)
            y += 20
    d.save(str(p)); d.close()


def photo_pdf(p, pages):                                # 글자층 없는 그림 PDF(사진 여러 장)
    d = fitz.open()
    for k in range(pages):
        im = Image.new("RGB", (400, 300), (30 + k * 10, 90, 160))
        ImageDraw.Draw(im).ellipse((120, 60, 280, 240), fill=(200, 150, 120))
        bp = TMP / ("_pp%d.png" % k)
        im.save(bp)
        pg = d.new_page(width=400, height=300)
        pg.insert_image(pg.rect, filename=str(bp))
    d.save(str(p)); d.close()


def photo_jpg(p):                                       # 글 없는 사진(어둡고 색 있음)
    im = Image.new("RGB", (640, 480), (40, 110, 60))
    ImageDraw.Draw(im).ellipse((200, 100, 440, 400), fill=(210, 160, 130))
    im.save(p, quality=90)


C_PDF = SRC / "명함스캔.pdf"; card_pdf(C_PDF)
D_PDF = SRC / "보고서.pdf"; doc_pdf(D_PDF, 3)
P_JPG = SRC / "얼굴.jpg"; photo_jpg(P_JPG)
P12 = SRC / "하위" / "사진묶음.pdf"; photo_pdf(P12, 12)
(SRC / "메모.txt").write_text("x", encoding="utf-8")
FOLD = TMP / "명함"
for sub in ("정리", "다중 원본", "pdf"):
    (FOLD / sub).mkdir(parents=True)
photo_jpg(FOLD / "정리" / "가짜_가짜사.jpg")
photo_jpg(FOLD / "새것.jpg")

try:
    from viewer.bizcard import standalone as SA
    import viewer.bizcard.addfiles as AF                 # 수정 전 코드: 없는 모듈
except Exception as e:
    chk(False, "준비 — viewer.bizcard.addfiles 가져오기", repr(e))
    finish()

# ════════ C 펼치기·판정 ════════
print("=== C 펼치기·판정 ===")
files, skipped = AF.expand([str(SRC)])
names = sorted(os.path.basename(f) for f in files)
chk(names == sorted(["명함스캔.pdf", "보고서.pdf", "얼굴.jpg", "사진묶음.pdf"]), "C 폴더 펼치기 — 하위까지 받는 파일만", str(names))
chk(skipped == 1, "C 받지 않는 파일 수(메모.txt)", str(skipped))
f2, _s = AF.expand([str(FOLD)])
chk([os.path.basename(f) for f in f2] == ["새것.jpg"], "C 명함 폴더 하위 정리·다중 원본·pdf 는 뺌", str(f2))
f3, _s = AF.expand([str(P_JPG), str(SRC / "얼굴.jpg"), str(SRC)])
chk(len(f3) == 4, "C 같은 파일 두 번은 하나", str(len(f3)))
f4, s4 = AF.expand([str(SRC)], exts=AF.PHOTO_EXTS)
chk([os.path.basename(x) for x in f4] == ["얼굴.jpg"] and s4 == 4, "C 사진만 펼치기 — PDF·txt 는 받지 않는 파일(D40)", str((f4, s4)))
chk(AF.classify(str(C_PDF))[0] == AF.CARD, "C 명함 크기 PDF = 명함", str(AF.classify(str(C_PDF))))
chk(AF.classify(str(D_PDF)) == (AF.DOC, 3), "C 글 많은 A4 PDF = 문서(3쪽)", str(AF.classify(str(D_PDF))))
chk(AF.classify(str(P_JPG), ocr=lambda im: "")[0] == AF.PHOTO, "C 글 없는 사진 = 사진")
chk(AF.classify(str(P12), ocr=lambda im: "") == (AF.PHOTO, 12), "C 글자층 없는 그림 PDF 12쪽 = 사진", str(AF.classify(str(P12), ocr=lambda im: "")))
card_img = SRC / "명함사진.png"
im = Image.new("RGB", (900, 520), "white")
dr = ImageDraw.Draw(im)
try:
    from PIL import ImageFont
    _f = ImageFont.truetype("malgun.ttf", 34)
except Exception:
    _f = None
for k in range(11):                                     # 글이 있어 보이는 그림(밝은 바탕·글 획) — 글 내용은 OCR 바꿔 끼움으로
    dr.text((30, 10 + k * 46), "가나다라 ABCDEFG 0123456 마바사아", fill="black", font=_f)
im.save(card_img)
fake_card = "홍길동 대표이사 가짜상사 Tel 02-0000-0001 M 010-0000-0001 user@example.com www.example.com"
fake_doc = " ".join("낱말%d" % k for k in range(90))
chk(AF.classify(str(card_img), ocr=lambda im: fake_card)[0] == AF.CARD, "C 글 있는 그림 + 명함 글(OCR) = 명함")
chk(AF.classify(str(card_img), ocr=lambda im: fake_doc)[0] == AF.DOC, "C 글 있는 그림 + 빽빽한 글(OCR) = 문서")
card_img.unlink()

# ════════ B 넘기기 ════════
print("=== B 넘기기 ===")
CALLS = []


class FakeP:
    def __init__(self, cmd, **kw):
        CALLS.append(list(cmd))
real_popen = subprocess.Popen
subprocess.Popen = FakeP
try:
    proc = SA.send_add([str(C_PDF), str(SRC)])
finally:
    subprocess.Popen = real_popen
chk(proc is not None and CALLS and SA.ARG in CALLS[-1] and SA.ADD_ARG in CALLS[-1], "B --bizcard --add 로 띄움", str(CALLS))
lst = CALLS[-1][CALLS[-1].index(SA.ADD_ARG) + 1] if CALLS and SA.ADD_ARG in CALLS[-1] else ""
chk(bool(lst) and os.path.basename(lst).startswith(SA.ADD_PREFIX) and SA.add_file_of(CALLS[-1]) == lst, "B 목록 파일 인자", lst)
got = SA.read_add(lst) if lst else []
chk(got == [str(C_PDF), str(SRC)] and not os.path.exists(lst), "B 목록 읽고 파일 지움", str(got))
MSGS = []
name = "polypdf_bizcard_add_srv_%d" % os.getpid()
srv = SA._single_instance(name, lambda: MSGS.append("show"), on_msg=lambda b: MSGS.append(b))
chk(srv is not None, "B 첫째 — 통로 열림")
lf = SA.write_add([str(P_JPG)])
# 둘째는 실제 쓰임처럼 다른 프로세스 — 한 스레드 안에서는 첫째가 읽지 못해 보낸 말이 버려진다
child = TMP / "second.py"
child.write_text(
    "import os, sys\n"
    "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
    "sys.path.insert(0, %r)\n"
    "from PyQt6.QtCore import QCoreApplication\n"
    "app = QCoreApplication(sys.argv[:1])\n"
    "from viewer.bizcard import standalone as SA\n"
    "r = SA._single_instance(%r, lambda: None, msg=SA.add_msg(%r))\n"
    "sys.exit(0 if r is None else 3)\n" % (HERE, name, lf), encoding="utf-8")
cp = real_popen([sys.executable, str(child)])
chk(pump(lambda: bool(MSGS), 30), "B 둘째(다른 프로세스) — add 말이 첫째에 닿음", str(MSGS))
pump(lambda: cp.poll() is not None, 10)
chk(cp.poll() == 0, "B 둘째는 넘기고 끝남(서버를 열지 않음)", str(cp.poll()))
chk(MSGS and SA.parse_msg(MSGS[0]) == ("add", lf), "B 말 = add <목록 파일>", str(MSGS[:1]))
os.remove(lf)

# ════════ A 메뉴 ════════
print("=== A 메뉴 ===")
import test_fixtures as _TFX
_TFX.autotag_off()
settings_store.set_picture_prefs({"bizcard_folder": str(FOLD)})
from viewer.app import MainWindow
from viewer.widgets.ctx_menu import CtxMenu
mw = MainWindow(); mw.resize(1200, 800); mw.show(); app.processEvents()
mw._prefs.setdefault("picture", {})["bizcard_folder"] = str(FOLD)
bt = mw.bookmark_tree
bt.load_folder(SRC)
pump(lambda: len(list(bt._iter_file_nodes())) >= 3, 15)
SENT = []
mw_send = SA.send_add
SA.send_add = lambda paths, **k: (SENT.append(list(paths)), object())[1]


def tree_menu(it):
    box = {}
    orig = QMenu.exec

    def fake_exec(menu, *a, **k):
        box["m"] = menu
    QMenu.exec = fake_exec
    try:
        bt._on_tree_context_menu(bt.tree.visualItemRect(it).center())
    finally:
        QMenu.exec = orig
    return box.get("m")


def texts(menu):
    return [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()] if menu else []


def find(menu, t):
    return next((a for a in (menu.actions() if menu else []) if a.text().split("\t")[0] == t), None)


fnodes = {Path(n.data(0, bt.DATA_FILE)).name: n for n in bt._iter_file_nodes()}
it = fnodes.get("보고서.pdf")
bt.tree.scrollToItem(it); app.processEvents()
m = tree_menu(it)
tx = texts(m)
chk(ADD not in tx and "새 명함 추가" in tx, "A PDF 책갈피창 PDF 파일 줄엔 '주소록에 사진 추가' 없음(그림·폴더만 — D40)", str(tx))
# 폴더 줄 — 트리 보기
try:
    bt.set_tree_view(True); pump(timeout=0.8)
except Exception:
    pass
fold_it = None
stack = [bt.tree.topLevelItem(i) for i in range(bt.tree.topLevelItemCount())]
while stack:
    x = stack.pop()
    if bt._is_folder_node(x) and Path(x.toolTip(0)).name == "하위":
        fold_it = x
        break
    stack.extend(x.child(i) for i in range(x.childCount()))
if fold_it is not None:
    bt.tree.scrollToItem(fold_it); app.processEvents()
    m = tree_menu(fold_it)
    a = find(m, ADD)
    if a is not None:
        a.trigger(); pump(timeout=0.3)
    chk(a is not None and SENT and SENT[-1] == [str(SRC / "하위")], "A 폴더 줄 — '주소록에 사진 추가' 가 있고 그 폴더를 넘김", str(SENT[-1:]))
    i_card = texts(m).index("새 명함 추가") if "새 명함 추가" in texts(m) else -9
    chk(texts(m).index(ADD) == i_card + 1 if ADD in texts(m) else False, "A '새 명함 추가' 바로 아래", str(texts(m)))
else:
    chk(False, "A 폴더 줄을 찾음(트리 보기)")
# 사진 메뉴(사진 세 메뉴 한 함수)
for where, want in (("strip", True), ("tree", True), ("body", False)):
    mm = CtxMenu(mw)
    mw._photo_menu_fill(mm, [str(P_JPG)], where)
    chk((ADD in texts(mm)) == want, "A 사진 메뉴 %s — '주소록에 사진 추가' %s" % (where, "있음" if want else "없음"), str(texts(mm)))
    if want and find(mm, ADD) is not None:
        find(mm, ADD).trigger(); pump(timeout=0.3)
        chk(SENT and SENT[-1] == [str(P_JPG)], "A 사진 메뉴 %s — 그 사진을 넘김" % where, str(SENT[-1:]))
# 명함 폴더가 비면 없음
mw._prefs["picture"]["bizcard_folder"] = ""
m = tree_menu(fnodes.get("보고서.pdf")) if fold_it is None else tree_menu(fold_it)
chk(ADD not in texts(m), "A 명함 폴더가 비면 책갈피창에 없음", str(texts(m)))
mm = CtxMenu(mw)
mw._photo_menu_fill(mm, [str(P_JPG)], "strip")
chk(ADD not in texts(mm), "A 명함 폴더가 비면 사진 메뉴에 없음")
SA.send_add = mw_send
mw._prefs["picture"]["bizcard_folder"] = str(FOLD)

# ════════ D PolyCardex ════════
print("=== D PolyCardex ===")
from viewer.bizcard import people as P, store as S
db = TMP / "local" / "bizcard.db"
st = S.BizcardStore(db)
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
fr = FOLD / "정리" / "가짜_가짜사.jpg"
cid = st.upsert({"front": str(fr), "name": "가짜", "company": "가짜사", "phones": [("cell", "010-0000-0009")]})
st.con.commit()
st.close()
from viewer.widgets import bizcard_find_dialog as FD


class Host:
    def __init__(self):
        self._thread_keep = []
        self.imports = []

    def _action_bizcard_import(self, folder=None, only=None):
        self.imports.append((folder, list(only or [])))


host = Host()
fd = FD.BizcardFindDialog(None, db=db, host=host)
fd._bz_folder = str(FOLD)
fd.resize(1100, 760); fd.show()
pump(lambda: fd.table.rowCount() == 1, 10)
SEEN = {}


def pick_exec(self):
    SEEN.setdefault("pick", []).append(self.lbl_note.text() if getattr(self, "lbl_note", None) else "")
    for r in range(self.lst.count()):
        if self.lst.item(r).data(FD.ROLE) == cid:
            self.lst.setCurrentRow(r)
    return 1
FD._CardPickDialog.exec = pick_exec
doc_img = SRC / "회의록사진.jpg"                         # 문서 내용이 든 그림(빽빽한 글) — 사진으로 넣는다(D40)
im = Image.new("RGB", (900, 1200), "white")
dr = ImageDraw.Draw(im)
for k in range(24):
    dr.text((30, 20 + k * 46), "회의록 %d 가나다라마바사 ABCDEFG 0123456" % k, fill="black", font=_f)
im.save(doc_img, quality=90)
CLS = []
AF_classify = AF.classify
AF.classify = lambda *a, **k: (CLS.append(1), AF_classify(*a, **k))[1]
ok = fd.add_from_viewer([str(C_PDF), str(D_PDF), str(P_JPG), str(doc_img), str(SRC / "메모.txt")])
chk(ok, "D add_from_viewer 시작")
chk(pump(lambda: bool(SEEN.get("pick")), 30), "D 확인 표 없이 바로 사람 고르기")
chk(getattr(fd, "add_dlg", None) is None, "D 갈래 확인 표는 없음")
chk(not CLS, "D 갈래 판정(OCR)은 부르지 않음", str(len(CLS)))
chk(SEEN.get("pick") and "2" in SEEN["pick"][0] and "문서" not in SEEN["pick"][0],
    "D 사람 고르기 창 — 사진 2장(얼굴·회의록 그림, PDF·txt 는 받지 않음)", str(SEEN.get("pick")))
chk(pump(lambda: len(getattr(fd, "last_photos", None) or []) == 2, 30), "D 인물 사진 2장 들어감", str(getattr(fd, "last_photos", None)))
made = list(getattr(fd, "last_photos", []) or [])
chk(len(made) == 2 and all(p.lower().endswith(".jpg") and os.path.exists(p) for p in made), "D 인물 사진 JPG", str(made))
chk(not ASKED, "D 10장 미만이면 묻지 않음", str(ASKED))
chk(not any("드라이브" in x or "문서" in x for x in INFO), "D 드라이브·문서 알림 없음", str(INFO))
chk(getattr(fd, "add_wizard", None) is None, "D 주소록에 사진 추가는 새 명함 추가 창을 열지 않음")
INFO.clear(); SEEN.clear()
fd.last_photos = []
fd.add_from_viewer([str(D_PDF), str(SRC / "메모.txt")])
chk(pump(lambda: any("넣을 사진이 없습니다" in x for x in INFO), 20), "D 그림이 없으면 '넣을 사진이 없습니다'", str(INFO))
chk(any("2" in x for x in INFO) and not SEEN.get("pick"), "D 받지 않는 파일 수 · 사람 고르기 없음", str(INFO))
INFO.clear()

print("=== D 10장 이상 ===")
SEEN.clear()
fd.last_photos = []
MANY = SRC / "열둘"
MANY.mkdir()
for k in range(12):
    photo_jpg(MANY / ("사진%02d.jpg" % k))
ANSWER["q"] = QMessageBox.StandardButton.No
fd.add_from_viewer([str(MANY)])
chk(pump(lambda: bool(ASKED), 30), "D 12장이면 정말 묻기")
pump(timeout=1.0)
chk(ASKED and "12" in ASKED[-1], "D 묻는 글에 장 수", str(ASKED[-1:]))
chk(not fd.last_photos, "D 아니요 = 넣지 않음")
ASKED.clear()
ANSWER["q"] = QMessageBox.StandardButton.Yes
fd.add_from_viewer([str(MANY)])
chk(pump(lambda: len(getattr(fd, "last_photos", []) or []) == 12, 60), "D 예 = 12장 넣음", str(len(fd.last_photos or [])))
AF.classify = AF_classify
finish()
