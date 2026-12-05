# -*- coding: utf-8 -*-
"""이메일 보내기 — 본 화면 책갈피창·사진 목록 우클릭 → PolyCardex 받는 사람 고르기 → Gmail API (명함 SOT §5.34, D34, 261205-13).
가짜 구글 서버(이 PC 안 http)·`example.com` 가짜 주소·가짜 PDF·임시 명함 DB 만(명함 SOT §2.1 — 실제 명함 값·실제 구글 없음).

사용자 원문: "명함이 활성화 되어 있고, 구글 이메일이 등록되어 있을 경우 PDF/그림모드의 책갈피창에서 파일들을 선택하여 옵션항목에
'이메일 보내기' 추가 … 좌측창의 탭의 그룹, 명단을 보며 오른쪽 창에 추가/삭제하여 선택 후 선택한 파일을 첨부하여 이메일을 보낼 수 있도록 함."
결정(D34): Gmail API 보내기 · 한 통, 숨은 참조 · 25MB 넘으면 드라이브 링크 · 카톡은 향후로.

A 메뉴 — 명함 모드이고 구글 연결(토큰 파일)이면 PDF 책갈피창 파일 줄(실제 우클릭)·사진 메뉴 tree·strip 에 '이메일 보내기'(명함에 추가 아래),
  폴더 줄·본문·연결 없음엔 없음. 누르면 고른 파일을 `--bizcard --mail <목록 파일>` 로 넘김
B 넘기기 — `--mail` 인자·`job_of`·단일 실행 말 `mail <목록 파일>`
C mailsend — 큰 파일부터 드라이브 링크로·MIME(받는 사람 = 나·숨은 참조 모두·한글 첨부 이름·본문 끝 링크)·범위에 gmail.send
D PolyCardex 보내기 창 — 전체/탭 명단(메일 있는 명함만·메일마다 한 줄)·추가·빼기·같은 주소 한 번·[보내기] 전엔 요청 없음 →
  확인 뒤 배경 보내기(드라이브 재개 업로드·누구나 보기 권한·Gmail 업로드 보내기) · Gmail 권한이 없으면 안내만
수정 전 코드: 메뉴 줄·`mailsend`·`send_mail`·`mail_from_viewer` 가 없어 모두 실패.
"""
import os, sys, tempfile, time, json, subprocess, faulthandler, threading, email
from email import policy
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_mail_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_mail_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")      # 명함 DB — 설정 파일은 시험 모드 폴더(qttest)
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "이메일 보내기", echo=False)
ASKED, INFO = [], []
ANSWER = {"q": QMessageBox.StandardButton.Yes}


def _question(*a, **k):
    ASKED.append(a[2] if len(a) > 2 else "")
    return ANSWER["q"]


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
        REQ.append(("GET", self.path, b"", self.headers.get("Authorization")))
        self._send({"files": []})

    def do_POST(self):
        b = self._body()
        REQ.append(("POST", self.path, b, self.headers.get("Authorization")))
        if self.path.startswith("/upload/drive/v3/files") and "uploadType=resumable" in self.path:
            self._send({}, headers={"Location": "http://127.0.0.1:%d/upload/session/%d" % (PORT, len(REQ))})
        elif self.path.startswith("/drive/v3/files/") and "/permissions" in self.path:
            self._send({"id": "perm1"})
        elif self.path.startswith("/drive/v3/files"):
            self._send({"id": "FOLDER1"})
        elif self.path.startswith("/upload/gmail/v1/users/me/messages/send"):
            self._send({"id": "MSG1"})
        else:
            self._send({}, 404)

    def do_PUT(self):
        b = self._body()
        REQ.append(("PUT", self.path, b, self.headers.get("Authorization")))
        self._send({"id": "FILE%d" % len(REQ)})

    def log_message(self, *a):
        pass


SRV = ThreadingHTTPServer(("127.0.0.1", 0), H)
PORT = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % PORT

# ── 가짜 자료 ──
SRC = TMP / "자료"
SRC.mkdir()
(SRC / "하위").mkdir()


def doc_pdf(p, pages=2):
    d = fitz.open()
    for k in range(pages):
        d.new_page().insert_text((50, 60), "page %d lorem ipsum" % (k + 1), fontsize=10)
    d.save(str(p)); d.close()


D_PDF = SRC / "보고서.pdf"; doc_pdf(D_PDF)
SMALL = SRC / "작은 표.pdf"; doc_pdf(SMALL, 1)
BIG = SRC / "큰 도면.pdf"
BIG.write_bytes(b"%PDF-1.4\n" + os.urandom(6000))
P_JPG = SRC / "얼굴.jpg"
from PIL import Image
Image.new("RGB", (64, 48), (40, 110, 60)).save(P_JPG)
FOLD = TMP / "명함"
FOLD.mkdir()

try:
    from viewer.bizcard import standalone as SA
    from viewer.bizcard import gsync_auth as A
    from viewer.bizcard import gsync_api as GA
    import viewer.bizcard.mailsend as MS                 # 수정 전 코드: 없는 모듈
except Exception as e:
    chk(False, "준비 — viewer.bizcard.mailsend 가져오기", repr(e))
    finish()

GA.DRIVE_BASE = BASE
MS.GMAIL_BASE = BASE
A.TOKEN_URL = BASE + "/token"

# ════════ C mailsend ════════
print("=== C mailsend ===")
sizes = {str(D_PDF): 500, str(SMALL): 300, str(BIG): 2000, str(P_JPG): 900}
att, lnk = MS.split_attach(list(sizes), limit=1700, size=lambda p: sizes[p])
chk(lnk == [str(BIG)] and att == [str(D_PDF), str(SMALL), str(P_JPG)], "C 넘으면 큰 파일부터 드라이브 링크로(차례 유지)", str((att, lnk)))
att, lnk = MS.split_attach(list(sizes), limit=1000, size=lambda p: sizes[p])
chk(lnk == [str(BIG), str(P_JPG)] and att == [str(D_PDF), str(SMALL)], "C 그래도 넘으면 다음 큰 것도", str((att, lnk)))
att, lnk = MS.split_attach(list(sizes), limit=10 ** 9, size=lambda p: sizes[p])
chk(not lnk and len(att) == 4, "C 한도 안이면 모두 첨부")
raw = MS.build_message("me@example.com", ["a@example.com", "b@example.com"], "제목 시험", "본문입니다",
                       [str(D_PDF)], [("큰 도면.pdf", "https://drive.example.com/x")])
msg = email.message_from_bytes(raw, policy=policy.default)
chk(msg["To"] == "me@example.com", "C 받는 사람 = 나", str(msg["To"]))
chk("a@example.com" in str(msg["Bcc"]) and "b@example.com" in str(msg["Bcc"]), "C 숨은 참조 = 고른 사람 모두", str(msg["Bcc"]))
chk(str(msg["Subject"]) == "제목 시험", "C 한글 제목", str(msg["Subject"]))
names = [p.get_filename() for p in msg.iter_attachments()]
chk(names == ["보고서.pdf"], "C 한글 첨부 이름", str(names))
body = msg.get_body(("plain",)).get_content()
chk("본문입니다" in body and "https://drive.example.com/x" in body and "큰 도면.pdf" in body, "C 본문 끝 드라이브 링크", body)
chk(A.SCOPE_GMAIL.endswith("/gmail.send") and A.SCOPE_GMAIL in A.scopes(gmail=True) and A.SCOPE_GMAIL not in A.scopes(),
    "C 범위 — 켰을 때만 gmail.send")
chk(MS.default_subject([str(D_PDF)]) == "보고서.pdf" and "외 1" in MS.default_subject([str(D_PDF), str(SMALL)]),
    "C 기본 제목", MS.default_subject([str(D_PDF), str(SMALL)]))

# ════════ B 넘기기 ════════
print("=== B 넘기기 ===")
CALLS = []


class FakeP:
    def __init__(self, cmd, **kw):
        CALLS.append(list(cmd))
real_popen = subprocess.Popen
subprocess.Popen = FakeP
try:
    proc = SA.send_mail([str(D_PDF), str(SMALL)])
finally:
    subprocess.Popen = real_popen
chk(proc is not None and CALLS and SA.ARG in CALLS[-1] and SA.MAIL_ARG in CALLS[-1], "B --bizcard --mail 로 띄움", str(CALLS))
kind, lf = SA.job_of(CALLS[-1]) if CALLS else ("", "")
chk(kind == "mail" and SA.read_add(lf) == [str(D_PDF), str(SMALL)] and not os.path.exists(lf), "B job_of = mail·목록 읽고 지움", kind)
chk(SA.job_of(["--bizcard", "--add", "x.json"]) == ("add", "x.json") and SA.job_of(["--bizcard"]) == ("", ""), "B job_of add·없음")
chk(SA.parse_msg(SA.add_msg("f.json", "mail")) == ("mail", "f.json") and SA.parse_msg(SA.add_msg("g.json")) == ("add", "g.json"),
    "B 단일 실행 말 mail·add")

# ════════ A 메뉴 ════════
print("=== A 메뉴 ===")
import test_fixtures as _TFX
_TFX.autotag_off()
settings_store.set_picture_prefs({"bizcard_folder": str(FOLD)})
try:
    A.token_path().unlink()
except OSError:
    pass
from viewer.app import MainWindow
from viewer.widgets.ctx_menu import CtxMenu
mw = MainWindow(); mw.resize(1200, 800); mw.show(); app.processEvents()
mw._prefs.setdefault("picture", {})["bizcard_folder"] = str(FOLD)
bt = mw.bookmark_tree
bt.load_folder(SRC)
pump(lambda: len(list(bt._iter_file_nodes())) >= 3, 15)
SENT = []
mw_send = SA.send_mail
SA.send_mail = lambda paths, **k: (SENT.append(list(paths)), object())[1]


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
tx = texts(tree_menu(it))
chk("명함에 추가" in tx and "이메일 보내기" not in tx, "A 구글 연결 없으면 '이메일 보내기' 없음", str(tx))
A.token_path().parent.mkdir(parents=True, exist_ok=True)
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE, A.SCOPE_GMAIL]}), encoding="utf-8")
m = tree_menu(it)
tx = texts(m)
chk("이메일 보내기" in tx, "A 명함 모드·구글 연결이면 PDF 파일 줄에 '이메일 보내기'", str(tx))
if "이메일 보내기" in tx:
    chk(tx.index("이메일 보내기") == tx.index("명함에 추가") + 1, "A 명함에 추가 바로 아래", str(tx))
    find(m, "이메일 보내기").trigger(); pump(timeout=0.3)
    chk(SENT and SENT[-1] == [str(D_PDF)], "A 누르면 그 파일을 넘김", str(SENT))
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
    tx = texts(tree_menu(fold_it))
    chk("이메일 보내기" not in tx, "A 폴더 줄엔 없음", str(tx))
for where, want in (("strip", True), ("tree", True), ("body", False)):
    mm = CtxMenu(mw)
    mw._photo_menu_fill(mm, [str(P_JPG)], where)
    chk(("이메일 보내기" in texts(mm)) == want, "A 사진 메뉴 %s — '이메일 보내기' %s" % (where, "있음" if want else "없음"), str(texts(mm)))
    if want and find(mm, "이메일 보내기") is not None:
        find(mm, "이메일 보내기").trigger(); pump(timeout=0.3)
        chk(SENT and SENT[-1] == [str(P_JPG)], "A 사진 메뉴 %s — 그 사진을 넘김" % where, str(SENT[-1:]))
mw._prefs["picture"]["bizcard_folder"] = ""
mm = CtxMenu(mw)
mw._photo_menu_fill(mm, [str(P_JPG)], "strip")
chk("이메일 보내기" not in texts(mm), "A 명함 폴더가 비면 없음")
SA.send_mail = mw_send
mw._prefs["picture"]["bizcard_folder"] = str(FOLD)

# ════════ D PolyCardex 보내기 창 ════════
print("=== D 보내기 창 ===")
from viewer.bizcard import people as P, store as S
db = TMP / "local" / "bizcard.db"
st = S.BizcardStore(db)
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
c1 = st.upsert({"front": str(FOLD / "a.jpg"), "name": "가나", "company": "가짜사", "emails": ["a@example.com"]})
c2 = st.upsert({"front": str(FOLD / "b.jpg"), "name": "다라", "company": "가짜사", "emails": ["b@example.com", "b2@example.com"]})
c3 = st.upsert({"front": str(FOLD / "c.jpg"), "name": "마바", "company": "가짜사", "emails": []})
c4 = st.upsert({"front": str(FOLD / "d.jpg"), "name": "사아", "company": "다른사", "emails": ["A@Example.com"]})
P.fav_init(st, "즐겨찾기")
gid = P.fav_add_group(st, "모임")
P.fav_add(st, gid, [c2, c3])
st.con.commit()
from viewer.bizcard import gsync_auth as _A2
_A2.set_client(st, "cid.apps.example.com", "")
st.close()
from viewer.widgets import bizcard_find_dialog as FD
from viewer.widgets import bizcard_mail_dialog as MD


class Host:
    def __init__(self):
        self._thread_keep = []


fd = FD.BizcardFindDialog(None, db=db, host=Host())
fd._bz_folder = str(FOLD)
fd.resize(1100, 760); fd.show()
pump(lambda: fd.table.rowCount() == 4, 10)
dlg = fd.mail_from_viewer([str(D_PDF), str(BIG), str(TMP / "없는.pdf")])
chk(isinstance(dlg, MD.MailDialog), "D 보내기 창 열림", repr(dlg))
if not isinstance(dlg, MD.MailDialog):
    finish()
pump(timeout=0.3)
chk(dlg.files() == [str(D_PDF), str(BIG)], "D 없는 파일은 뺌", str(dlg.files()))
left = [dlg.lst_left.item(i).data(MD.ROLE)[1] for i in range(dlg.lst_left.count())]
chk(sorted(left) == ["A@Example.com", "a@example.com", "b2@example.com", "b@example.com"], "D 전체 — 메일 있는 명함만·메일마다 한 줄", str(left))
tabs = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
chk(tabs[:1] == ["전체"] and "모임" in tabs, "D 탭 줄 = 전체 + 즐겨찾기 탭", str(tabs))
dlg.tabs.setCurrentIndex(tabs.index("모임")); pump(timeout=0.2)
left = [dlg.lst_left.item(i).data(MD.ROLE)[1] for i in range(dlg.lst_left.count())]
chk(sorted(left) == ["b2@example.com", "b@example.com"], "D 탭 고르면 그 탭 명단(메일 없는 사람 뺌)", str(left))
dlg.add_tab_all()
chk(sorted(dlg.recipients()) == ["b2@example.com", "b@example.com"], "D 탭 모두 추가", str(dlg.recipients()))
dlg.tabs.setCurrentIndex(0); pump(timeout=0.2)
dlg.ed_find.setText("가나"); pump(timeout=0.3)
chk(dlg.lst_left.count() == 1, "D 찾기 칸으로 거름", str(dlg.lst_left.count()))
dlg.lst_left.item(0).setSelected(True)
dlg.add_selected()
dlg.ed_find.setText(""); pump(timeout=0.3)
for i in range(dlg.lst_left.count()):                     # 같은 주소(대소문자만 다름) — 한 번만
    dlg.lst_left.item(i).setSelected(dlg.lst_left.item(i).data(MD.ROLE)[1] == "A@Example.com")
dlg.add_selected()
chk(sorted(x.lower() for x in dlg.recipients()) == ["a@example.com", "b2@example.com", "b@example.com"], "D 같은 주소는 한 번", str(dlg.recipients()))
for i in range(dlg.lst_right.count()):
    dlg.lst_right.item(i).setSelected(dlg.lst_right.item(i).data(MD.ROLE)[1] == "b2@example.com")
dlg.remove_selected()
chk(sorted(dlg.recipients()) == ["a@example.com", "b@example.com"], "D 빼기", str(dlg.recipients()))
chk(dlg.ed_subject.text() == "보고서.pdf 외 1개", "D 기본 제목", dlg.ed_subject.text())
chk(not [r for r in REQ if "gmail" in r[1]], "D [보내기] 전엔 구글에 아무 요청 없음")
MS.ATTACH_MAX = 3000                                        # 큰 도면(6KB) 은 드라이브 링크로
dlg.refresh_files()
link_rows = [dlg.lst_files.item(i).text() for i in range(dlg.lst_files.count())]
chk(any("큰 도면.pdf" in t and "드라이브" in t for t in link_rows), "D 첨부 목록 — 넘는 파일은 드라이브 링크 표시", str(link_rows))
A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)    # 토큰 서버 대신 메모리 접근 토큰
dlg.ed_body.setPlainText("자료 보냅니다")
ANSWER["q"] = QMessageBox.StandardButton.No
ASKED.clear()
dlg.send()
chk(ASKED and "2" in ASKED[-1], "D [보내기] — 확인 묻기(받는 사람 수)", str(ASKED))
pump(timeout=0.5)
chk(not [r for r in REQ if "gmail" in r[1]], "D 확인에서 아니요 = 보내지 않음")
ANSWER["q"] = QMessageBox.StandardButton.Yes
dlg.send()
chk(pump(lambda: dlg.result_info is not None, 30), "D 배경 보내기 끝")
res = dlg.result_info or {}
chk(not res.get("error"), "D 보내기 성공", str(res))
up = [r for r in REQ if r[0] == "POST" and "uploadType=resumable" in r[1]]
put = [r for r in REQ if r[0] == "PUT"]
perm = [r for r in REQ if "/permissions" in r[1]]
gm = [r for r in REQ if r[1].startswith("/upload/gmail/v1/users/me/messages/send")]
chk(len(up) == 1 and json.loads(up[0][2]).get("name") == "큰 도면.pdf" and json.loads(up[0][2]).get("parents") == ["FOLDER1"], "D 큰 파일은 드라이브 재개 업로드", str([r[1] for r in up]))
chk(len(put) == 1 and put[0][2] == BIG.read_bytes(), "D 드라이브 업로드 내용 그대로")
chk(len(perm) == 1 and json.loads(perm[0][2]) == {"role": "reader", "type": "anyone"}, "D 링크가 있는 누구나 보기 권한",
    str([p[2] for p in perm]))
chk(len(gm) == 1 and "uploadType=media" in gm[0][1] and gm[0][3] == "Bearer ACCESS-FAKE", "D Gmail 업로드 보내기 한 통", str([g[1] for g in gm]))
if gm:
    sm = email.message_from_bytes(gm[0][2], policy=policy.default)
    chk(sm["To"] == "me@example.com" and "a@example.com" in str(sm["Bcc"]) and "b@example.com" in str(sm["Bcc"]),
        "D 보낸 메일 — 받는 사람 나·숨은 참조 둘", str((sm["To"], sm["Bcc"])))
    chk([p.get_filename() for p in sm.iter_attachments()] == ["보고서.pdf"], "D 첨부 = 작은 파일만")
    bd = sm.get_body(("plain",)).get_content()
    chk("자료 보냅니다" in bd and "drive.google.com" in bd and "큰 도면.pdf" in bd, "D 본문 + 드라이브 링크", bd)
chk("2" in dlg.lbl_status.text(), "D 끝 글 — 보낸 사람 수", dlg.lbl_status.text())
dlg.close()

print("=== D Gmail 권한 없음 ===")
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS]}), encoding="utf-8")
INFO.clear()
n0 = len(REQ)
d2 = fd.mail_from_viewer([str(D_PDF)])
chk(d2 is None and INFO and "Gmail" in INFO[-1], "D Gmail 권한 없으면 안내만(창 없음)", str(INFO[-1:]))
chk(len(REQ) == n0, "D 권한 없음 — 요청 없음")
from viewer.widgets.bizcard_gsync_dialog import LoginWorker
lw = LoginWorker("cid", "", True, None, True)
chk(lw._a[-1] is True, "D 로그인 일꾼이 gmail 범위를 받음", str(lw._a))
finish()
