# -*- coding: utf-8 -*-
"""새 명함 추가·명함에 사진·문서 추가 — 본 화면 우클릭 한 줄을 둘로 (명함 SOT §5.33, D37, 261207-32).
가짜 구글 서버(이 PC 안 http)·가짜 그림·가짜 문서·임시 명함 폴더·임시 명함 DB 만(명함 SOT §2.1 — 실제 명함 값·실제 구글 없음).

사용자 원문(종전 이름을 바꿈): "책갈피 창 등의 옵션에 '명함에 추가' -> '새 명함 추가'로 … 명함의 '새 명함 추가' 창에 파일을 띄움" ·
"'명함에 사진·문서 추가' 항목을 추가하여 사진을 기존 명함의 사진으로 추가함. 추가한 사진의 명단은 '최근' 항목에 넣음(… 문서일 경우
그 문서를 그대로 구글 드라이브로 저장하고, 주소를 해당 명단에 저장)" · "메모의 내용도 검색되도록 … 모든 리스트(명함이 없는 사람도 포함)" ·
"리스트의 정렬을 이름, 회사, 등록일 등으로 선택". 결정(D37): 링크가 있는 누구나 · 웹 주소(URL) 칸 · 연결 없으면 알리고 문서는 넣지 않음 · 명함찾기 '최근' 탭.

A 메뉴 — 명함 모드면 PDF 책갈피창 파일 줄(실제 우클릭)·사진 메뉴 tree·strip 에 '새 명함 추가'·'명함에 사진·문서 추가' 두 줄(이 차례),
  '새 명함 추가' 는 `--card`, '명함에 사진·문서 추가' 는 `--add` 로 넘김
B 넘기기 — `send_card` 의 `--card <목록 파일>`·`job_of` = card·단일 실행 말 `card <목록 파일>`·차례 줄의 card 일이 `cards_from_viewer` 로
C 펼치기 — any_ext 면 그림·PDF 밖 파일도(숨은 파일 빼고), 아니면 받지 않는 파일
D 새 명함 추가 — 갈래 판정 없이(OCR 안 부름) 새 명함 추가 단계 창 1단계 목록에 들어감
E 문서 → 드라이브 — 가짜 서버에 'PolyCardex 명함 문서' 폴더·올리기·'누구나 보기'·`?s=doc` 링크가 그 명단 웹 주소 칸 끝·수정일 오늘·'최근' 탭·
  사진은 인물 사진·명함 그림 없는 명단도 고를 수 있음·같은 링크 두 번 안 넣음
F 넣지 않는 때 — 연결 없음/드라이브 권한 없음 = 요청 없이 알림(사진은 넣음) · Drive API 꺼짐(403) = 갈래 글·웹 주소 그대로 ·
  공유 실패 = 올린 파일 지움 · 사진 자리 없는 명단이면 사진은 알리고 안 넣음
G 사람 고르기 — 모든 명단·메모로 찾기·정렬(이름·회사·등록일·수정일)·고른 정렬 기억
수정 전 코드: `send_card`·`cards_from_viewer`·`docdrive`·메뉴 두 줄·정렬 풀다운이 없어 실패.
"""
import os, sys, tempfile, time, json, subprocess, faulthandler, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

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
modal_guard.install(label=lambda: "명함에 사진·문서 추가", echo=False)
CARD, ADD = "새 명함 추가", "명함에 사진·문서 추가"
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


# ── 가짜 구글 서버 ──
REQ = []
MODE = {"drive": "", "share": ""}                      # drive = 403cfg(Drive API 꺼짐) · share = 403(공유 실패)


class H(BaseHTTPRequestHandler):
    def _send(self, obj, code=200, headers=None):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        REQ.append(("GET", unquote(self.path.replace("+", " ")), b""))
        self._send({"files": []})

    def do_POST(self):
        b = self._body()
        REQ.append(("POST", self.path, b))
        if self.path.startswith("/upload/drive/v3/files") and MODE["drive"] == "403cfg":
            self._send({"error": {"code": 403, "errors": [{"reason": "accessNotConfigured"}]}}, 403)
        elif self.path.startswith("/upload/drive/v3/files"):
            self._send({}, headers={"Location": "http://127.0.0.1:%d/upload/session/%d" % (PORT, len(REQ))})
        elif "/permissions" in self.path and MODE["share"] == "403":
            self._send({"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}}, 403)
        elif "/permissions" in self.path:
            self._send({"id": "perm1"})
        elif self.path.startswith("/drive/v3/files"):
            self._send({"id": "FOLDER1"})
        else:
            self._send({}, 404)

    def do_PUT(self):
        b = self._body()
        REQ.append(("PUT", self.path, b))
        self._send({"id": "FILE%d" % len(REQ)})

    def do_DELETE(self):
        REQ.append(("DELETE", self.path, b""))
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


SRV = ThreadingHTTPServer(("127.0.0.1", 0), H)
PORT = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % PORT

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

try:
    from viewer.bizcard import standalone as SA
    from viewer.bizcard import addfiles as AF
    from viewer.bizcard import gsync_auth as A
    from viewer.bizcard import gsync_api as GA
    import viewer.bizcard.docdrive as DD                  # 수정 전 코드: 없는 모듈
except Exception as e:
    chk(False, "준비 — viewer.bizcard.docdrive 가져오기", repr(e))
    finish()
GA.DRIVE_BASE = BASE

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
f2, s2 = AF.expand([str(SRC)], any_ext=True)
chk(sorted(os.path.basename(x) for x in f1) == ["명함사진.jpg", "얼굴.jpg"] and s1 == 1, "C 보통은 그림·PDF 만(docx 는 받지 않는 파일, 숨은 파일은 세지 않음)",
    str((f1, s1)))
chk(sorted(os.path.basename(x) for x in f2) == ["명함사진.jpg", "얼굴.jpg", "회의 자료.docx"] and s2 == 0, "C any_ext 면 docx 도(숨은 파일 빼고)",
    str((f2, s2)))
chk(AF.is_other(str(DOCX)) and not AF.is_other(str(P_JPG)), "C is_other")
u = DD.doc_link("F1")
chk(u.endswith("/file/d/F1/view?s=doc"), "C 문서 링크 ?s=doc", u)
from viewer.bizcard import gsync as G
chk(G.url_label(u) == "" and not G.photo_links([u]), "C 문서 링크는 구글 싱크 면 이름표·인물 사진 링크가 아님")
chk(DD.merge_urls(["https://www.example.com", u], [DD.doc_link("F1"), DD.doc_link("F2")]) ==
    ["https://www.example.com", u, DD.doc_link("F2")], "C 같은 파일 id 는 한 번")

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
chk(CARD in tx and ADD in tx and tx.index(ADD) == tx.index(CARD) + 1, "A 책갈피창 파일 줄 — '새 명함 추가' 바로 아래 '명함에 사진·문서 추가'", str(tx))
chk("명함에 추가" not in tx, "A 옛 한 줄은 없음", str(tx))
if find(m, CARD) is not None:
    find(m, CARD).trigger(); pump(timeout=0.3)
chk(SENT and SENT[-1][0] == "card", "A '새 명함 추가' = send_card", str(SENT))
if find(m, ADD) is not None:
    find(m, ADD).trigger(); pump(timeout=0.3)
chk(SENT and SENT[-1][0] == "add", "A '명함에 사진·문서 추가' = send_add", str(SENT))
for where, want in (("strip", True), ("tree", True), ("body", False)):
    mm = CtxMenu(mw)
    mw._photo_menu_fill(mm, [str(P_JPG)], where)
    t2 = texts(mm)
    chk((CARD in t2 and ADD in t2) == want, "A 사진 메뉴 %s — 두 줄 %s" % (where, "있음" if want else "없음"), str(t2))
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
A.set_client(st, "cid.apps.example.com", "")
st.close()
from viewer.widgets import bizcard_find_dialog as FD
from viewer.widgets import bizcard_add_dialog as BA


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
chk(getattr(fd, "add_dlg", None) is None, "D 사진·문서 확인 표는 뜨지 않음")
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

print("=== E 문서 → 드라이브 ===")
TOKEN = json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com", "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE]})
A.token_path().parent.mkdir(parents=True, exist_ok=True)
A.token_path().write_text(TOKEN, encoding="utf-8")
A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)
WHO = {"id": c2}
SEEN = {}


def sort_exec(self):
    SEEN["kinds"] = {os.path.basename(p): k for p, k, _n in self.items()}
    return 1


def pick_exec(self):
    SEEN.setdefault("pick", []).append((self.lbl_note.text() if self.lbl_note else "", ids(self)))
    for r in range(self.lst.count()):
        if self.lst.item(r).data(FD.ROLE) == WHO["id"]:
            self.lst.setCurrentRow(r)
    return 1
BA.AddSortDialog.exec = sort_exec
FD._CardPickDialog.exec = pick_exec
AF.classify = lambda path, ocr=None: (AF.PHOTO, 1)
fd.last_photos = []
REQ.clear()
fd.take_job("add", [str(P_JPG), str(DOCX)])
chk(pump(lambda: "kinds" in SEEN, 20), "E 확인 표")
chk(SEEN.get("kinds") == {"얼굴.jpg": AF.PHOTO, "회의 자료.docx": AF.DOC}, "E 갈래 — 사진·문서(docx)", str(SEEN.get("kinds")))
chk(SEEN.get("pick") and {c1, c2, c3} <= set(SEEN["pick"][0][1]), "E 사람 고르기 후보 = 모든 명단", str(SEEN.get("pick")))
chk(pump(lambda: getattr(fd, "doc_result", None) is not None and bool(fd.last_photos), 30), "E 올리기·사진 끝")
res = getattr(fd, "doc_result", {}) or {}
chk(not res.get("error") and len(res.get("links") or []) == 1, "E 올리기 성공", str(res))
gets = [p for m_, p, _b in REQ if m_ == "GET"]
chk(any(DD.DRIVE_FOLDER in p for p in gets), "E 폴더 'PolyCardex 명함 문서'", str(gets[:2]))
perms = [b for m_, p, b in REQ if m_ == "POST" and "/permissions" in p]
chk(perms and json.loads(perms[0]) == {"role": "reader", "type": "anyone"}, "E 공유 = 링크가 있는 누구나 보기", str(perms))
ups = [b for m_, p, b in REQ if m_ == "POST" and "uploadType=resumable" in p]
chk(ups and json.loads(ups[0]).get("name") == "회의 자료.docx", "E 파일 이름 그대로", str(ups[:1]))
pump(timeout=0.3)
card = P.card_by_id(fd._store(), c2)
urls = list(card.get("urls") or [])
chk(len(urls) == 1 and urls[0].endswith("?s=doc") and "/file/d/FILE" in urls[0], "E 그 명단 웹 주소 칸에 ?s=doc 링크", str(urls))
chk(card.get("edited") == FD._today(), "E 수정일 오늘", str(card.get("edited")))
chk(c2 in [c["id"] for c in P.recent_list(fd._store())], "E '최근' 탭에 들어감")
pf = fd._photo_front(card)
chk(pf and len(P.person_photos(pf)) == 1, "E 그림 없는 명단에도 인물 사진(명함 폴더 자리)", str(pf))
n_before = len(urls)
fd.store_doc_links(c2, [urls[0]])
chk(len(P.card_by_id(fd._store(), c2).get("urls") or []) == n_before, "E 같은 링크는 두 번 안 넣음")

print("=== F 넣지 않는 때 ===")
# F1 드라이브 권한 없음(연결은 있음) — 요청 없이 알림, 사진은 넣음
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com", "scopes": [A.SCOPE_CONTACTS]}), encoding="utf-8")
SEEN.clear(); INFO.clear(); REQ.clear()
fd.last_photos = []
fd.doc_result = None
WHO["id"] = c3
fd.take_job("add", [str(P_JPG), str(DOCX)])
chk(pump(lambda: bool(fd.last_photos), 30), "F1 드라이브 권한 없어도 사진은 넣음")
chk(any("문서 1개는 넣지 않았습니다" in x for x in INFO), "F1 문서는 넣지 않았다고 알림", str(INFO))
chk(not REQ and not (P.card_by_id(fd._store(), c3).get("urls") or []), "F1 드라이브 요청 없음·웹 주소 그대로", str(REQ[:2]))
chk(c3 in [c["id"] for c in P.recent_list(fd._store())], "F1 사진이 들어갔으니 '최근' 에")
# F2 연결 없음
A.token_path().unlink()
INFO.clear(); REQ.clear()
chk(fd.docs_to_drive(c3, [str(DOCX)]) is False and any("드라이브" in x for x in INFO) and not REQ, "F2 연결 없음 — 알림만", str(INFO))
# F3 Drive API 꺼짐
A.token_path().write_text(TOKEN, encoding="utf-8")
MODE["drive"] = "403cfg"
INFO.clear(); fd.doc_result = None
fd.docs_to_drive(c3, [str(DOCX)])
chk(pump(lambda: fd.doc_result is not None, 20) and fd.doc_result.get("error") == "drive_off", "F3 Drive API 꺼짐 = drive_off", str(fd.doc_result))
chk(any("Google Drive API" in x for x in INFO), "F3 콘솔에서 켜라는 알림", str(INFO))
chk(not (P.card_by_id(fd._store(), c3).get("urls") or []), "F3 웹 주소 그대로")
MODE["drive"] = ""
# F4 공유 실패 — 올린 파일 지움
MODE["share"] = "403"
REQ.clear(); fd.doc_result = None
fd.docs_to_drive(c3, [str(DOCX)])
chk(pump(lambda: fd.doc_result is not None, 20) and fd.doc_result.get("error"), "F4 공유 실패", str(fd.doc_result))
chk(any(m_ == "DELETE" and "/drive/v3/files/FILE" in p for m_, p, _b in REQ), "F4 올린 파일을 지움(공개 파일만 남지 않게)", str([(m_, p) for m_, p, _b in REQ]))
MODE["share"] = ""
# F5 사진 자리 없는 명단(명함 폴더 없음) — 사진은 알리고 안 넣음
fd._bz_folder = ""
SEEN.clear(); INFO.clear()
fd.last_photos = []
fd.take_job("add", [str(P_JPG)])
chk(pump(lambda: any("인물 사진 자리가 없어" in x for x in INFO), 20), "F5 사진 자리 없으면 알림", str(INFO))
pump(timeout=0.5)
chk(not fd.last_photos, "F5 사진은 넣지 않음")
fd._bz_folder = str(FOLD)
AF.classify = _cls
finish()
