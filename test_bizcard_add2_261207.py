# -*- coding: utf-8 -*-
"""새 명함 추가·주소록에 사진 추가 — 본 화면 우클릭 한 줄을 둘로 (명함 SOT §5.33, D37·D40, 261207-32·261207-37).
가짜 그림·가짜 문서·임시 명함 폴더·임시 명함 DB 만(명함 SOT §2.1 — 실제 명함 값 없음).

사용자 원문(종전 이름을 바꿈): "책갈피 창 등의 옵션에 '명함에 추가' -> '새 명함 추가'로 … 명함의 '새 명함 추가' 창에 파일을 띄움" ·
"메모의 내용도 검색되도록 … 모든 리스트(명함이 없는 사람도 포함)" · "리스트의 정렬을 이름, 회사, 등록일 등으로 선택".
(261207-37) "옵션에 '명함에 사진.문서 추가' -> '주소록에 사진 추가'로 수정. 문서는 추가하지 않으며, 사진파일인데, 문서 내용이 포함된 것은 추가할 수 있음"
결정(D37 → D40): 문서 드라이브 올리기·갈래 확인 표 없앰 · PDF 받지 않음 · 명함찾기 '최근' 탭.

A 메뉴 — 명함 모드면 PDF 책갈피창 PDF 파일 줄엔 '새 명함 추가' 만(그림·폴더 줄에만 '주소록에 사진 추가'), 사진 메뉴 tree·strip 엔 두 줄(이 차례),
  '새 명함 추가' 는 `--card`, '주소록에 사진 추가' 는 `--add` 로 넘김
B 넘기기 — `send_card` 의 `--card <목록 파일>`·`job_of` = card·단일 실행 말 `card <목록 파일>`·차례 줄의 card 일이 `cards_from_viewer` 로
C 펼치기 — 그림·PDF 만(docx 는 받지 않는 파일, 숨은 파일은 세지 않음) · 옛 문서 드라이브 모듈은 없음
D 새 명함 추가 — 갈래 판정 없이(OCR 안 부름) 새 명함 추가 단계 창 1단계 목록에 들어감
E 주소록에 사진 추가 — docx 는 받지 않고 사진만 · 명함 그림 없는 명단에도 인물 사진 · '최근' 탭 · 웹 주소 칸 그대로
F 사진 자리 없는 명단(명함 폴더 없음)이면 사진은 알리고 안 넣음
G 사람 고르기 — 모든 명단·메모로 찾기·정렬(이름·회사·등록일·수정일)·고른 정렬 기억
수정 전 코드(261207-37): 메뉴 이름이 종전 이름이고 docx 를 문서로 받아 확인 표가 떠 실패.
"""
import os, sys, tempfile, time, subprocess, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_add2_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_add2_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")      # 명함 DB — 설정 파일은 시험 모드 폴더(qttest)
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "주소록에 사진 추가", echo=False)
CARD, ADD = "새 명함 추가", "주소록에 사진 추가"
ASKED, INFO = [], []


def _question(*a, **k):
    ASKED.append(a[2] if len(a) > 2 else "")
    return QMessageBox.StandardButton.Yes


def _info(*a, **k):
    INFO.append(a[2] if len(a) > 2 else "")
    return QMessageBox.StandardButton.Ok
QMessageBox.question = staticmethod(_question)
QMessageBox.information = staticmethod(_info)
QMessageBox.warning = staticmethod(_info)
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


def photo_jpg(p, color=(40, 110, 60)):
    im = Image.new("RGB", (640, 480), color)
    ImageDraw.Draw(im).ellipse((200, 100, 440, 400), fill=(210, 160, 130))
    im.save(p, quality=90)


P_JPG = SRC / "얼굴.jpg"; photo_jpg(P_JPG)
C_JPG = SRC / "하위" / "명함사진.jpg"; photo_jpg(C_JPG, (230, 230, 230))
DOCX = SRC / "회의 자료.docx"; DOCX.write_bytes(b"PK\x03\x04 fake docx")
(SRC / ".숨은파일").write_bytes(b"x")
FOLD = TMP / "명함"
for sub in ("정리", "다중 원본", "pdf"):
    (FOLD / sub).mkdir(parents=True)
photo_jpg(FOLD / "정리" / "가짜_가짜사.jpg")

from viewer.bizcard import standalone as SA
from viewer.bizcard import addfiles as AF

# ════════ B 넘기기 ════════
print("=== B 넘기기 ===")
CALLS = []


class FakeP:
    def __init__(self, cmd, **kw):
        CALLS.append(list(cmd))
real_popen = subprocess.Popen
subprocess.Popen = FakeP
try:
    proc = SA.send_card([str(C_JPG), str(SRC)])
finally:
    subprocess.Popen = real_popen
chk(proc is not None and CALLS and SA.ARG in CALLS[-1] and "--card" in CALLS[-1], "B 새 명함 추가 = --bizcard --card", str(CALLS))
kind, lf = SA.job_of(CALLS[-1][1:] if CALLS else [])
chk(kind == "card" and os.path.basename(lf).startswith(SA.ADD_PREFIX), "B job_of = ('card', 목록 파일)", str((kind, lf)))
chk(SA.read_add(lf) == [str(C_JPG), str(SRC)] and not os.path.exists(lf), "B 목록 읽고 지움")
chk(SA.parse_msg(SA.add_msg("x.json", "card")) == ("card", "x.json"), "B 단일 실행 말 card <목록 파일>")
chk(SA.parse_msg(SA.add_msg("x.json", "add")) == ("add", "x.json"), "B add 말은 그대로")

# ════════ C 펼치기 ════════
print("=== C 펼치기 ===")
f1, s1 = AF.expand([str(SRC)])
import importlib.util
chk(importlib.util.find_spec("viewer.bizcard.docdrive") is None, "C 옛 문서 드라이브 모듈(docdrive)은 없음(D40)")
f2, s2 = AF.expand([str(SRC)], exts=AF.PHOTO_EXTS)
chk(sorted(os.path.basename(x) for x in f2) == ["명함사진.jpg", "얼굴.jpg"] and s2 == 1, "C 사진만 펼치기(docx 는 받지 않는 파일)", str((f2, s2)))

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
MENU = TMP / "메뉴"                                     # PDF 모드 책갈피창은 PDF 를 보인다
MENU.mkdir()
import fitz
_d = fitz.open(); _d.new_page().insert_text((50, 60), "page 1", fontsize=10); _d.save(str(MENU / "보고서.pdf")); _d.close()
bt.load_folder(MENU)
pump(lambda: len(list(bt._iter_file_nodes())) >= 1, 15)
SENT = []
_sc, _sa = SA.send_card, getattr(SA, "send_add", None)
SA.send_card = lambda paths, **k: (SENT.append(("card", list(paths))), object())[1]
SA.send_add = lambda paths, **k: (SENT.append(("add", list(paths))), object())[1]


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
if it is not None:
    bt.tree.scrollToItem(it); app.processEvents()
m = tree_menu(it) if it is not None else None
tx = texts(m)
chk(CARD in tx and ADD not in tx, "A 책갈피창 PDF 파일 줄 — '새 명함 추가' 만('주소록에 사진 추가' 는 그림·폴더 줄만, D40)", str(tx))
chk("명함에 추가" not in tx, "A 옛 한 줄은 없음", str(tx))
if find(m, CARD) is not None:
    find(m, CARD).trigger(); pump(timeout=0.3)
chk(SENT and SENT[-1][0] == "card", "A '새 명함 추가' = send_card", str(SENT))
for where, want in (("strip", True), ("tree", True), ("body", False)):
    mm = CtxMenu(mw)
    mw._photo_menu_fill(mm, [str(P_JPG)], where)
    t2 = texts(mm)
    chk((CARD in t2 and ADD in t2) == want, "A 사진 메뉴 %s — 두 줄 %s" % (where, "있음" if want else "없음"), str(t2))
    if want:
        chk(t2.index(ADD) == t2.index(CARD) + 1, "A 사진 메뉴 %s — '새 명함 추가' 바로 아래 '주소록에 사진 추가'" % where, str(t2))
        find(mm, ADD).trigger(); pump(timeout=0.3)
        chk(SENT and SENT[-1] == ("add", [str(P_JPG)]), "A 사진 메뉴 %s — '주소록에 사진 추가' = send_add" % where, str(SENT[-1:]))
    if want and find(mm, CARD) is not None:
        find(mm, CARD).trigger(); pump(timeout=0.3)
        chk(SENT[-1] == ("card", [str(P_JPG)]), "A 사진 메뉴 %s — 새 명함 추가로 그 사진" % where, str(SENT[-1:]))
SA.send_card, SA.send_add = _sc, _sa


# ════════ D·E·F·G PolyCardex ════════
from viewer.bizcard import people as P, store as S, vcard as V
db = TMP / "local" / "bizcard.db"
st = S.BizcardStore(db)
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
c1 = st.upsert({"front": str(FOLD / "정리" / "가짜_가짜사.jpg"), "name": "가짜", "company": "하나상사", "scanned": "2026-01-05",
                "urls": ["https://www.example.com"]})
c2 = st.upsert({"front": V.CONTACT_PREFIX + "fake1", "name": "나다", "company": "가짜사", "scanned": "2026-03-01",
                "memo": "골프 모임에서 만남"})
c3 = st.upsert({"front": V.CONTACT_PREFIX + "fake2", "name": "라마", "company": "", "scanned": "2025-12-01"})
st.con.commit()
st.close()
from viewer.widgets import bizcard_find_dialog as FD


class Host:
    def __init__(self):
        self._thread_keep = []


fd = FD.BizcardFindDialog(None, db=db, host=Host())
fd._bz_folder = str(FOLD)
fd.resize(1100, 760); fd.show()
pump(lambda: fd.table.rowCount() == 3, 10)

print("=== D 새 명함 추가 ===")
CLS = []
_cls = AF.classify
AF.classify = lambda *a, **k: (CLS.append(1), _cls(*a, **k))[1]
fd.take_job("card", [str(SRC / "하위"), str(P_JPG)])
wz = None
chk(pump(lambda: getattr(fd, "add_wizard", None) is not None, 20), "D card 일 → 새 명함 추가 단계 창")
wz = getattr(fd, "add_wizard", None)
chk(wz is not None and pump(lambda: not wz.busy and len(wz.files) == 2, 20), "D 1단계 목록에 두 장(폴더 펼침)", str(getattr(wz, "files", None)))
chk(not CLS, "D 갈래 판정(OCR)은 부르지 않음", str(len(CLS)))
chk(getattr(fd, "add_dlg", None) is None, "D 갈래 확인 표는 뜨지 않음")
AF.classify = _cls
if wz is not None:
    for x in list(wz.files):
        chk(os.path.dirname(os.path.abspath(x)) == os.path.abspath(str(FOLD)), "D 명함 폴더 맨 위에 복사", x)
    from PyQt6.QtWidgets import QMessageBox as _MB
    _q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: _MB.StandardButton.No)   # 닫을 때 '뺄까요' — 아니요
    wz.close()
    QMessageBox.question = _q
    pump(lambda: not wz.isVisible(), 5)
    fd.add_wizard = None

print("=== G 사람 고르기 ===")
pick = FD._CardPickDialog(fd, [fd._store()._row(r) for r in fd._store().con.execute("SELECT * FROM cards")], "t", store=fd._store())


def ids(dlg):
    return [dlg.lst.item(i).data(FD.ROLE) for i in range(dlg.lst.count())]


chk(set(ids(pick)) == {c1, c2, c3}, "G 모든 명단(그림 없는 명단도)", str(ids(pick)))
chk(ids(pick) == [c1, c2, c3], "G 기본 정렬 이름(가짜·나다·라마)", str(ids(pick)))
pick.ed.setText("골프")
chk(ids(pick) == [c2], "G 메모로 찾기", str(ids(pick)))
pick.ed.setText("")
pick.cb_sort.setCurrentIndex(pick.cb_sort.findData("company"))
chk(ids(pick) == [c2, c1, c3], "G 회사 정렬(가짜사·하나상사·빈 칸 뒤)", str(ids(pick)))
pick.cb_sort.setCurrentIndex(pick.cb_sort.findData("scanned"))
chk(ids(pick) == [c2, c1, c3], "G 등록일 정렬(최근 먼저)", str(ids(pick)))
chk("2026-03-01" in pick.lst.item(0).text(), "G 날짜 정렬이면 줄에 날짜", pick.lst.item(0).text())
chk(fd._store().meta_get(FD.PICK_SORT_KEY, "") == "scanned", "G 고른 정렬 기억(meta)")
pick2 = FD._CardPickDialog(fd, [], "t", store=fd._store())
chk(pick2.cb_sort.currentData() == "scanned", "G 다음 창도 그 정렬")
pick.close(); pick2.close()

print("=== E 주소록에 사진 추가 ===")
WHO = {"id": c2}
SEEN = {}


def pick_exec(self):
    SEEN.setdefault("pick", []).append((self.lbl_note.text() if self.lbl_note else "", ids(self)))
    for r in range(self.lst.count()):
        if self.lst.item(r).data(FD.ROLE) == WHO["id"]:
            self.lst.setCurrentRow(r)
    return 1
FD._CardPickDialog.exec = pick_exec
fd.last_photos = []
INFO.clear()
fd.take_job("add", [str(P_JPG), str(DOCX)])
chk(pump(lambda: bool(SEEN.get("pick")), 20), "E 확인 표 없이 사람 고르기")
chk(getattr(fd, "add_dlg", None) is None, "E 갈래 확인 표 없음")
chk(SEEN.get("pick") and {c1, c2, c3} <= set(SEEN["pick"][0][1]), "E 사람 고르기 후보 = 모든 명단", str(SEEN.get("pick")))
chk(SEEN.get("pick") and "1" in SEEN["pick"][0][0] and "문서" not in SEEN["pick"][0][0], "E 사진 1장(docx 는 받지 않음)", str(SEEN.get("pick")))
chk(pump(lambda: bool(fd.last_photos), 30), "E 사진 들어감")
pump(timeout=0.3)
card = P.card_by_id(fd._store(), c2)
chk(not (card.get("urls") or []), "E 웹 주소 칸 그대로(문서 링크 없음)", str(card.get("urls")))
chk(c2 in [c["id"] for c in P.recent_list(fd._store())], "E '최근' 탭에 들어감")
pf = fd._photo_front(card)
chk(pf and len(P.person_photos(pf)) == 1, "E 그림 없는 명단에도 인물 사진(명함 폴더 자리)", str(pf))
chk(not any("드라이브" in x for x in INFO), "E 드라이브 알림 없음", str(INFO))

print("=== F 넣지 않는 때 ===")
# F5 사진 자리 없는 명단(명함 폴더 없음) — 사진은 알리고 안 넣음
fd._bz_folder = ""
WHO["id"] = c3
SEEN.clear(); INFO.clear()
fd.last_photos = []
fd.take_job("add", [str(P_JPG)])
chk(pump(lambda: any("인물 사진 자리가 없어" in x for x in INFO), 20), "F5 사진 자리 없으면 알림", str(INFO))
pump(timeout=0.5)
chk(not fd.last_photos, "F5 사진은 넣지 않음")
fd._bz_folder = str(FOLD)
finish()
