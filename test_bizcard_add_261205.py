# -*- coding: utf-8 -*-
"""명함에 사진·문서 추가(종전 한 줄 '명함에 사진·문서 추가' 의 사진·문서 갈래) — 본 화면 책갈피창·사진 목록 우클릭 → PolyCardex 에서 인물 사진
(명함 SOT §5.33, D33·D37, 261205-12·261207-32). 가짜 그림·가짜 PDF·임시 명함 폴더·임시 명함 DB 만(명함 SOT §2.1 — 실제 명함 값 없음).
'새 명함 추가'·문서 드라이브·'최근'·사람 고르기 정렬은 test_bizcard_add2_261207.py.

사용자 원문(261205-12, 종전 이름): "명함모드가 활성화되어 있을 때 pdf/그림모드에서 책갈피창에서 폴더나, 파일 들을 선택 후 옵션항목으로 '명함에 사진·문서 추가' 항목 추가 …"
결정(D33): 자동 판정 + 확인 표 · 갈래별로 한 번에 · 기존 명함 고르기 창. (D37, 261207-32) 메뉴를 둘로 — 이 검사는 '명함에 사진·문서 추가'.

A 메뉴 — 명함 폴더가 정해지면 PDF 책갈피창 파일·폴더 줄(실제 우클릭)·사진 메뉴 tree·strip 에 '명함에 사진·문서 추가'(도구 묶음 맨 끝 둘째),
  본문·책갈피 줄·명함 폴더 없음엔 없음. 누르면 고른 파일·폴더 모두를 `--bizcard --add <목록 파일>` 로 넘김
B 넘기기 — 목록 파일 읽고 지움 · `--add` 인자 · 단일 실행 통로로 `add <목록 파일>` 이 첫째에 닿음
C 펼치기·판정 — 하위 폴더·받지 않는 파일 수·명함 폴더 하위(정리·다중 원본·pdf) 뺌 · 명함 크기 PDF = 명함 · 글 많은 PDF = 문서 ·
  글 없는 그림 = 사진 · OCR 판정(바꿔 끼움) 명함/서류 · 쪽 범위 읽기
D PolyCardex — 확인 표(갈래 사진·문서 — 명함 판정도 사진, 그림·PDF 밖 파일은 문서·바꾸기) → 사람 고르기(장 수) →
  인물 사진 JPG(PDF 쪽 그려서) · 구글 연결이 없으면 문서는 알리고 넣지 않음 · 10장 이상이면 정말 묻기(아니요 = 사진 안 넣음)
수정 전 코드: 메뉴 줄·`addfiles`·`send_add`·`add_from_viewer` 가 없어 모두 실패.
"""
import os, sys, tempfile, time, json, subprocess, faulthandler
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
from PyQt6.QtTest import QTest
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_add_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_add_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")      # 명함 DB — 설정 파일은 시험 모드 폴더(qttest, autotag_off 가 확인)
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "명함에 사진·문서 추가", echo=False)
ADD = "명함에 사진·문서 추가"                              # 메뉴 이름(261207-32 D37 — 종전 한 줄 이름은 둘로 나뉨)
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
chk(AF.parse_pages("1-2, 5, 9", 6) == [0, 1, 4], "C 쪽 범위 '1-2, 5, 9'(6쪽) → 1·2·5쪽", str(AF.parse_pages("1-2, 5, 9", 6)))
chk(AF.parse_pages("3-1", 3) == [0, 1, 2] and AF.parse_pages("", 3) == [], "C 거꾸로 범위·빈 칸")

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
chk(ADD in tx, "A PDF 책갈피창 파일 줄에 '명함에 사진·문서 추가'", str(tx))
if ADD in tx:
    ia = tx.index(ADD)
    chk(ia > tx.index("즐겨찾기에 추가") if "즐겨찾기에 추가" in tx else True, "A 도구 묶음 — 즐겨찾기에 추가 뒤", str(tx))
    find(m, ADD).trigger(); pump(timeout=0.3)
    chk(SENT and SENT[-1] == [str(D_PDF)], "A 누르면 그 파일을 넘김", str(SENT))
# 여러 파일 고르기 — Ctrl+클릭(실제 마우스)
from PyQt6.QtCore import Qt
i2 = fnodes.get("명함스캔.pdf")
bt.tree.setCurrentItem(it); app.processEvents()
QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
                 bt.tree.visualItemRect(i2).center())
pump(timeout=0.3)
m = tree_menu(i2)
a = find(m, ADD)
if a is not None:
    a.trigger(); pump(timeout=0.3)
chk(a is not None and SENT and sorted(SENT[-1]) == sorted([str(D_PDF), str(C_PDF)]), "A 고른 두 파일 모두 넘김", str(SENT[-1:]))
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
    chk(a is not None and SENT and SENT[-1] == [str(SRC / "하위")], "A 폴더 줄 — 그 폴더를 넘김", str(SENT[-1:]))
else:
    chk(False, "A 폴더 줄을 찾음(트리 보기)")
# 사진 메뉴(사진 세 메뉴 한 함수)
for where, want in (("strip", True), ("tree", True), ("body", False)):
    mm = CtxMenu(mw)
    mw._photo_menu_fill(mm, [str(P_JPG)], where)
    chk((ADD in texts(mm)) == want, "A 사진 메뉴 %s — '명함에 사진·문서 추가' %s" % (where, "있음" if want else "없음"), str(texts(mm)))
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
from viewer.widgets import bizcard_add_dialog as BA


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


def sort_exec(self):
    SEEN["kinds"] = {os.path.basename(p): k for p, k, _n in self.items()}
    SEEN["head"] = self.lbl_head.text()
    SEEN["memo_opts"] = [self._combos[r].itemData(i) for r, (p, _k, _n) in enumerate(self._items) if p.endswith(".txt")
                         for i in range(self._combos[r].count())]
    self.set_kind(str(card_img2), AF.DOC)               # 사람이 갈래를 바꿈(사진 → 문서)
    self.set_kind(str(D_PDF), AF.PHOTO)                 # 문서 → 사진(쪽마다 그림으로)
    return 1


def pick_exec(self):
    SEEN.setdefault("pick", []).append(self.lbl_note.text() if getattr(self, "lbl_note", None) else "")
    for r in range(self.lst.count()):
        if self.lst.item(r).data(FD.ROLE) == cid:
            self.lst.setCurrentRow(r)
    return 1
BA.AddSortDialog.exec = sort_exec
FD._CardPickDialog.exec = pick_exec
card_img2 = SRC / "명함사진2.jpg"
photo_jpg(card_img2)
AF_classify = AF.classify


def stub_classify(path, ocr=None):
    if os.path.basename(path) == "명함사진2.jpg":
        return (AF.CARD, 1)
    return AF_classify(path, ocr=lambda im: "")
AF.classify = stub_classify
ok = fd.add_from_viewer([str(C_PDF), str(D_PDF), str(P_JPG), str(card_img2), str(SRC / "메모.txt")])
chk(ok, "D add_from_viewer 시작")
chk(pump(lambda: "kinds" in SEEN, 30), "D 판정 뒤 확인 표")
# (261207-32 D37) 표 갈래는 사진·문서 둘 — 명함 판정도 사진, 그림·PDF 밖 파일(메모.txt)은 판정 없이 문서
chk(SEEN.get("kinds") == {"명함스캔.pdf": AF.PHOTO, "보고서.pdf": AF.DOC, "얼굴.jpg": AF.PHOTO, "명함사진2.jpg": AF.PHOTO,
                          "메모.txt": AF.DOC}, "D 확인 표 갈래(명함 판정 → 사진·txt → 문서)", str(SEEN.get("kinds")))
chk(AF.PHOTO not in (SEEN.get("memo_opts") or [AF.PHOTO]), "D 그림·PDF 가 아닌 파일엔 '사진' 갈래가 없음", str(SEEN.get("memo_opts")))
chk("사진 3" in SEEN.get("head", "") and "문서 2" in SEEN.get("head", ""), "D 머리 글 '사진 n · 문서 k'", SEEN.get("head", ""))
chk(pump(lambda: bool(getattr(fd, "last_photos", None)), 30), "D 인물 사진이 들어감")
pump(timeout=0.3)
chk(SEEN.get("pick") and "5" in SEEN["pick"][0] and "2" in SEEN["pick"][0],
    "D 사람 고르기 창 — 사진 5장(명함스캔 1 + 보고서 3쪽 + 얼굴 1)·문서 2개", str(SEEN.get("pick")))
made = list(getattr(fd, "last_photos", []) or [])
chk(len(made) == 5 and all(p.lower().endswith(".jpg") and os.path.exists(p) for p in made), "D 인물 사진 JPG 5장", str(made))
ok_dpi = False
for p in made:
    with Image.open(p) as im:
        if im.size[0] > 1000:                             # A4 쪽을 PHOTO_PDF_DPI 로 그림
            ok_dpi = True
chk(ok_dpi, "D PDF 쪽은 그림으로 그려 넣음")
chk(not ASKED, "D 10장 미만이면 묻지 않음", str(ASKED))
chk(any("문서 2개" in x and "드라이브" in x for x in INFO), "D 구글 연결이 없으면 문서는 넣지 않고 알림(사진은 넣음)", str(INFO))
chk(getattr(fd, "add_wizard", None) is None, "D 사진·문서 추가는 새 명함 추가 창을 열지 않음")
INFO.clear()

print("=== D 10장 이상 ===")
SEEN.clear()
fd.last_photos = []
BA.AddSortDialog.exec = lambda self: 1
ANSWER["q"] = QMessageBox.StandardButton.No
fd.add_from_viewer([str(P12)])
chk(pump(lambda: bool(ASKED), 30), "D 12장이면 정말 묻기")
pump(timeout=1.0)
chk(ASKED and "12" in ASKED[-1], "D 묻는 글에 장 수", str(ASKED[-1:]))
chk(not fd.last_photos, "D 아니요 = 넣지 않음")
ASKED.clear()
ANSWER["q"] = QMessageBox.StandardButton.Yes
fd.add_from_viewer([str(P12)])
chk(pump(lambda: len(getattr(fd, "last_photos", []) or []) == 12, 60), "D 예 = 12장 넣음", str(len(fd.last_photos or [])))
AF.classify = AF_classify
finish()
