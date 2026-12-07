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
E (261205-15) 5xx·시간 초과에도 보내기 요청 한 번·보낸 뒤 [보내기] 꺼짐·403 reason 가르기·받은 범위 = 토큰 응답 scope(수정 전 9 실패)
F (261205-16, 사용자 보고 '보내기 창이 떠 있을 때 PDF 창에서 이메일 보내기 → 명함 화면 종료') 실제 둘째 프로세스의 단일 실행 말로 —
  열린 보내기 창에 파일 더함(같은 파일 한 번·받는 사람·본문 그대로)·보낸 뒤면 새 창·명함에 추가 흐름 중 온 일은 끝난 뒤·
  일 처리 예외 기록·[권한 받기]·`--bizcard` 의 crash_bizcard.log (수정 전 코드로 8 실패 — scratch 사본에서 확인)
H (261205-29, 점검 261205-27 H1) 보내기가 확실히 실패하면 올린 드라이브 파일을 지움(모름 `unknown` 은 그대로)·
  보내는 중 명함찾기를 닫으면 묻고 [아니요] 그대로·[예] 끝난 뒤 닫힘·보내기 창을 닫은 뒤 결과는 명함찾기 아래 줄·
  드라이브 경고에 '링크가 있는 누구나'
I (261205-40, 점검 261205-39 H1·L6·점검 261205-27 M1~M4) 앞 창이 보내는 중일 때 새 창이 생겨도 닫기 확인·미룬 닫기 뒤 실패면 다시 묻기·
  드라이브 단계 403 은 드라이브 갈래·Esc 도 확인과 크기 기억·닫은 보내기 창 지움·큰 파일 덩어리 올리기
"""
import os, sys, tempfile, time, json, subprocess, faulthandler, threading, email, re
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
BOXES = []                                                  # (261205-22) 드라이브 경고 확인 — 사람이 누르는 대신


def _box_exec(box):
    names = {b.text(): b for b in box.buttons()}
    BOXES.append({"text": box.text() + " / " + box.informativeText(), "buttons": list(names),
                  "default": box.defaultButton().text() if box.defaultButton() else ""})
    ASKED.append(BOXES[-1]["text"])
    want = QMessageBox.ButtonRole.AcceptRole if ANSWER["q"] == QMessageBox.StandardButton.Yes else QMessageBox.ButtonRole.RejectRole
    for b in box.buttons():
        if box.buttonRole(b) == want:
            b.click()                                       # 실제 단추 누름 → clickedButton
            break
    return box.result()
QMessageBox.exec = _box_exec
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
RANGES = []                                             # PUT 의 Content-Range(I — 덩어리 올리기)
MODE = {"gmail": "ok", "scope": "", "drive": ""}                    # E: gmail = ok·500·slow·403cfg·403scope, scope = 토큰 응답 scope


class H(BaseHTTPRequestHandler):
    def _send(self, obj, code=200, headers=None):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        try:
            self.wfile.write(b)
        except OSError:                                  # 늦은 응답 — 받는 쪽이 이미 시간 초과로 끊음
            pass

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        REQ.append(("GET", self.path, b"", self.headers.get("Authorization")))
        self._send({"files": []})

    def do_POST(self):
        b = self._body()
        REQ.append(("POST", self.path, b, self.headers.get("Authorization")))
        if self.path.startswith("/upload/drive/v3/files") and "uploadType=resumable" in self.path and MODE.get("drive"):
            r = {"403cfg": "accessNotConfigured", "403scope": "insufficientPermissions"}[MODE["drive"]]   # I: 드라이브 단계 403
            self._send({"error": {"code": 403, "errors": [{"reason": r}]}}, 403)
        elif self.path.startswith("/upload/drive/v3/files") and "uploadType=resumable" in self.path:
            self._send({}, headers={"Location": "http://127.0.0.1:%d/upload/session/%d" % (PORT, len(REQ))})
        elif self.path.startswith("/drive/v3/files/") and "/permissions" in self.path:
            self._send({"id": "perm1"})
        elif self.path.startswith("/drive/v3/files"):
            self._send({"id": "FOLDER1"})
        elif self.path.startswith("/upload/gmail/v1/users/me/messages/send"):
            g = MODE["gmail"]
            if g == "500":
                self._send({"error": {"code": 500, "status": "INTERNAL"}}, 500)
            elif g == "slow":
                time.sleep(2.5)                          # 구글은 받았는데 응답이 늦음
                self._send({"id": "MSG1"})
            elif g == "slow403":                         # I: 늦게 실패(미룬 닫기 뒤 실패)
                time.sleep(2.0)
                self._send({"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}}, 403)
            elif g == "403cfg":
                self._send({"error": {"code": 403, "errors": [{"reason": "accessNotConfigured"}]}}, 403)
            elif g == "403scope":
                self._send({"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}}, 403)
            else:
                self._send({"id": "MSG1"})
        elif self.path.startswith("/token"):
            self._send({"access_token": "ACCESS-NEW", "expires_in": 3600, "scope": MODE["scope"]})
        else:
            self._send({}, 404)

    def do_DELETE(self):
        REQ.append(("DELETE", self.path, b"", self.headers.get("Authorization")))
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PUT(self):
        b = self._body()
        cr = self.headers.get("Content-Range") or ""
        REQ.append(("PUT", self.path, b, self.headers.get("Authorization")))
        RANGES.append(cr)
        m = re.match(r"bytes (\d+)-(\d+)/(\d+)$", cr)
        if m and int(m.group(2)) + 1 < int(m.group(3)):         # 재개 업로드 — 덜 받음(구글: 308 + Range)
            self.send_response(308)
            self.send_header("Range", "bytes=0-%s" % m.group(2))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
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
MS.MSG_RESERVE = 0                                         # (261205-59) 작은 가짜 파일로 한도를 시험 — 머리·본문 몫 0
MS_SMALL_MAX = getattr(MS, "mail_size", lambda n: n)(BIG.stat().st_size) - 1   # 큰 도면(6KB)만 넘는 한도(인코딩 뒤 크기)
A.TOKEN_URL = BASE + "/token"

# ════════ C mailsend ════════
print("=== C mailsend ===")
sizes = {str(D_PDF): 500, str(SMALL): 300, str(BIG): 2000, str(P_JPG): 900}
_ms = getattr(MS, "mail_size", lambda n: n)                  # (261205-59) 한도는 메일에 실리는 크기로 — 수정 전엔 원본 크기
att, lnk = MS.split_attach(list(sizes), limit=_ms(500) + _ms(300) + _ms(900), size=lambda p: sizes[p])
chk(lnk == [str(BIG)] and att == [str(D_PDF), str(SMALL), str(P_JPG)], "C 넘으면 큰 파일부터 드라이브 링크로(차례 유지)", str((att, lnk)))
att, lnk = MS.split_attach(list(sizes), limit=_ms(500) + _ms(300), size=lambda p: sizes[p])
chk(lnk == [str(BIG), str(P_JPG)] and att == [str(D_PDF), str(SMALL)], "C 그래도 넘으면 다음 큰 것도", str((att, lnk)))
att, lnk = MS.split_attach(list(sizes), limit=10 ** 9, size=lambda p: sizes[p])
chk(not lnk and len(att) == 4, "C 한도 안이면 모두 첨부")
# (261205-59, 점검 261205-47 J1 사용자 결정 ①) 25MB 는 base64 인코딩 뒤 — 원본 19MB 는 메일로 약 25.9MB
one = {"원본19MB.pdf": 19_000_000}
att, lnk = MS.split_attach(list(one), size=lambda p: one[p])
chk(lnk == ["원본19MB.pdf"], "C 원본 19MB 는 인코딩 뒤 25MB 를 넘어 드라이브 링크로(원본 크기로 재지 않음)", str((att, lnk)))
one = {"원본18MB.pdf": 18_000_000}
att, lnk = MS.split_attach(list(one), size=lambda p: one[p])
chk(att == ["원본18MB.pdf"], "C 원본 18MB 는 인코딩 뒤에도 한도 안 — 첨부", str((att, lnk)))
real = MS.build_message("me@example.com", ["a@example.com"], "제목", "본문", [str(BIG)], [])
chk(len(real) <= _ms(BIG.stat().st_size) + 2000 and _ms(BIG.stat().st_size) >= BIG.stat().st_size * 4 // 3,
    "C 잰 크기(mail_size)가 실제 메일의 첨부 부분과 맞음", str((len(real), _ms(BIG.stat().st_size))))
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
chk("새 명함 추가" in tx and "이메일 보내기" not in tx, "A 구글 연결 없으면 '이메일 보내기' 없음", str(tx))
A.token_path().parent.mkdir(parents=True, exist_ok=True)
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE, A.SCOPE_GMAIL]}), encoding="utf-8")
m = tree_menu(it)
tx = texts(m)
chk("이메일 보내기" in tx, "A 명함 모드·구글 연결이면 PDF 파일 줄에 '이메일 보내기'", str(tx))
if "이메일 보내기" in tx:
    chk(tx.index("이메일 보내기") == tx.index("새 명함 추가") + 1,
        "A PDF 파일 줄은 '새 명함 추가' 바로 아래('주소록에 사진 추가' 는 그림·폴더 줄만 — D40, 261207-37)", str(tx))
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
MS.ATTACH_MAX = MS_SMALL_MAX                                        # 큰 도면(6KB) 은 드라이브 링크로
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
# (261205-22) 드라이브로 갈 파일이 있으면 [보내기] 때 따로 경고 — 회사가 드라이브를 막으면 받는 쪽이 못 연다(사용자 지시)
bx = BOXES[-1] if BOXES else {}
chk(len(BOXES) == 2, "G 드라이브 링크로 갈 파일이 있으면 [보내기] 때 경고 창(아니요·예 두 번 모두)", str(len(BOXES)))
chk("큰 도면.pdf" in bx.get("text", "") and "보고서.pdf" not in bx.get("text", "") and "드라이브" in bx.get("text", "")
    and "막" in bx.get("text", ""), "G 경고 — 링크로 갈 파일 이름·드라이브를 막은 회사는 못 연다는 뜻", bx.get("text", ""))
chk("드라이브 링크로 보내기" in bx.get("buttons", []) and bx.get("default") == "취소", "G 경고 단추 — [드라이브 링크로 보내기]·[취소](기본 취소)", str(bx))
N_BOX = len(BOXES)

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

# ════════ E 261205-15 — 중복 발송·권한 없음 ════════
print("=== E 중복 발송·권한 ===")
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE, A.SCOPE_GMAIL]}), encoding="utf-8")
A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)
MS.ATTACH_MAX = 10 ** 9


def gmail_posts():
    return len([r for r in REQ if r[1].startswith("/upload/gmail/v1/users/me/messages/send")])


def one_send(mode):
    MODE["gmail"] = mode
    d = fd.mail_from_viewer([str(SMALL)])
    d.lst_left.item(0).setSelected(True)
    d.add_selected()
    n0 = gmail_posts()
    d.send()
    pump(lambda: d.result_info is not None, 40)
    pump(timeout=0.5)
    return d, gmail_posts() - n0


GA_TIMEOUT = GA.HTTP_TIMEOUT
GA.HTTP_TIMEOUT = 1                                       # 가짜 서버는 2.5초 늦게 답함
GA.RETRY_WAITS = (0.05, 0.05, 0.05)
d, n = one_send("500")
chk(n == 1, "E 5xx 여도 Gmail 보내기 요청은 한 번만(다시 보내지 않음)", str(n))
chk((d.result_info or {}).get("error") == "unknown" and "보낸편지함" in d.lbl_status.text(), "E 5xx — '보냈는지 모름'·보낸편지함 확인 안내",
    str((d.result_info, d.lbl_status.text())))
d.close()
d, n = one_send("slow")
chk(n == 1, "E 응답이 늦어도(시간 초과) 한 번만", str(n))
chk((d.result_info or {}).get("error") == "unknown", "E 시간 초과 — '보냈는지 모름'", str(d.result_info))
d.close()
GA.HTTP_TIMEOUT = GA_TIMEOUT
d, n = one_send("ok")
chk(n == 1 and not (d.result_info or {}).get("error"), "E 보내기 성공 한 통", str(d.result_info))
chk(not d.btn_send.isEnabled() and d.send() is False, "E 보낸 뒤 [보내기] 꺼짐 — 같은 창에서 또 보내지 않음")
chk(gmail_posts() - (n0 := gmail_posts()) == 0, "E 다시 눌러도 요청 없음")
d.close()
d, n = one_send("403cfg")
chk((d.result_info or {}).get("error") == "api_off" and "Gmail API" in d.lbl_status.text(), "E 403 accessNotConfigured — 'Gmail API 꺼짐' 안내",
    str((d.result_info, d.lbl_status.text())))
d.close()
d, n = one_send("403scope")
chk((d.result_info or {}).get("error") == "perm" and "insufficientPermissions" in d.lbl_status.text(), "E 403 범위 모자람 — 권한 없음 + 구글 reason",
    str((d.result_info, d.lbl_status.text())))
d.close()
MODE["gmail"] = "ok"
# 받은 범위 = 구글이 토큰 응답으로 준 것(요청한 것 아님)
from viewer import secure_store
A._MEM.clear()
A.token_path().write_text(json.dumps({"refresh": secure_store.protect_text("RT-FAKE"), "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS, A.SCOPE_GMAIL]}), encoding="utf-8")
MODE["scope"] = A.SCOPE_CONTACTS + " openid email"        # 동의 화면에서 Gmail 을 뺀 연결
chk(A.granted_gmail(), "E (준비) 토큰 파일은 gmail 을 받았다고 적힘")
A.access_token("cid", "")
chk(not A.granted_gmail(), "E 토큰을 새로 받으면 구글이 준 범위로 고쳐 적음(gmail 없음)", str(A.load_state().get("scopes")))
chk("RT-FAKE" not in A.token_path().read_text(encoding="utf-8"), "E 갱신 토큰은 평문으로 남지 않음")
MODE["scope"] = A.SCOPE_CONTACTS + " " + A.SCOPE_GMAIL
A._MEM.clear()
A.access_token("cid", "")
chk(A.granted_gmail(), "E 범위를 받으면 다시 '받음'")
import urllib.parse, urllib.request


def fake_browser(url):                                    # 구글 로그인 대신 — 루프백 주소로 인가 코드를 넘김
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    back = q["redirect_uri"][0] + "/?" + urllib.parse.urlencode({"code": "CODE", "state": q["state"][0]})
    threading.Thread(target=lambda: urllib.request.urlopen(back, timeout=5).read(), daemon=True).start()
MODE["scope"] = A.SCOPE_CONTACTS + " openid email"        # Gmail 을 요청했지만 사용자가 동의 화면에서 뺌
TOKEN_REPLY = {"refresh_token": "RT2-FAKE"}
_orig_post = A._post
A._post = lambda url, data: dict(_orig_post(url, data), **TOKEN_REPLY)
A.login("cid", "", drive=False, open_url=fake_browser, timeout=10, gmail=True)
A._post = _orig_post
chk(not A.granted_gmail(), "E 로그인도 구글이 준 범위로 적음(요청한 gmail 이 아니라)", str(A.load_state().get("scopes")))

# ════════ F 261205-16 — 보내기 창이 열린 채 PDF 창에서 다시 '이메일 보내기' · 명함에 추가 흐름 중 온 일 ════════
print("=== F 열린 창에 더하기·차례 줄 ===")
from PyQt6.QtCore import QTimer
GMAIL_TOKEN = json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                          "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE, A.SCOPE_GMAIL]})
A.token_path().write_text(GMAIL_TOKEN, encoding="utf-8")
A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)
MODE["gmail"] = "ok"
HOOKED = []
sys.excepthook = lambda *e: HOOKED.append(e[1])


def old_handler(data):                                    # 수정 전 run() 의 on_msg 와 같은 일(job_handler 가 없을 때)
    k, f = SA.parse_msg(data)
    paths = SA.read_add(f) if f else []
    if paths:
        fn = fd.mail_from_viewer if k == "mail" else fd.add_from_viewer
        QTimer.singleShot(0, lambda: fn(paths))


SRV_NAME = "polypdf_mail_f_%d" % os.getpid()
handler = SA.job_handler(lambda: fd, lambda: None) if hasattr(SA, "job_handler") else old_handler
SRVF = SA._single_instance(SRV_NAME, lambda: None, on_msg=handler)
CHILD = TMP / "second.py"
CHILD.write_text(
    "import os, sys\nos.environ['QT_QPA_PLATFORM']='offscreen'\nsys.path.insert(0, %r)\n"
    "from PyQt6.QtCore import QCoreApplication\napp = QCoreApplication(sys.argv[:1])\n"
    "from viewer.bizcard import standalone as SA\n"
    "r = SA._single_instance(sys.argv[1], lambda: None, msg=SA.add_msg(sys.argv[3], sys.argv[2]))\n"
    "sys.exit(0 if r is None else 3)\n" % HERE, encoding="utf-8")


def second(kind, paths):
    """실제 둘째 프로세스 — PDF 창의 '이메일 보내기'·'주소록에 사진 추가' 가 띄우는 것과 같이 단일 실행 통로로 말을 보낸다."""
    lf = SA.write_add(paths)
    p = subprocess.Popen([sys.executable, str(CHILD), SRV_NAME, kind, lf])
    pump(lambda: p.poll() is not None, 30)
    return p.returncode


d1 = fd.mail_from_viewer([str(D_PDF)])
d1.lst_left.item(0).setSelected(True)
d1.add_selected()
d1.ed_body.setPlainText("본문 그대로")
rc0 = second("mail", [str(SMALL)])
chk(rc0 == 0, "F (준비) 둘째 프로세스가 첫째에게 말을 넘김", str(rc0))
pump(lambda: str(SMALL) in d1.files(), 5)
pump(timeout=0.3)
chk(fd._mail_dlg is d1 and d1.files() == [str(D_PDF), str(SMALL)], "F 열린 보내기 창에 파일을 더함(새 창 아님)",
    str((fd._mail_dlg is d1, [os.path.basename(f) for f in d1.files()])))
chk(len(d1.recipients()) == 1 and d1.ed_body.toPlainText() == "본문 그대로", "F 받는 사람·본문 그대로")
chk("1" in d1.lbl_status.text() and d1.isVisible() and fd.isVisible(), "F '파일 1개를 더했습니다'·두 창 그대로", d1.lbl_status.text())
open_mail = [w for w in QApplication.topLevelWidgets() if isinstance(w, MD.MailDialog) and w.isVisible()]
chk(len(open_mail) == 1, "F 보내기 창은 하나", str(len(open_mail)))
second("mail", [str(SMALL)])
pump(timeout=1.0)
chk(d1.files() == [str(D_PDF), str(SMALL)], "F 같은 파일은 한 번만", str(len(d1.files())))
n0 = gmail_posts()
d1.send()
pump(lambda: d1.result_info is not None, 30)
chk(gmail_posts() - n0 == 1 and not (d1.result_info or {}).get("error"), "F 더한 창에서 한 통", str(d1.result_info))
second("mail", [str(P_JPG)])
pump(lambda: fd._mail_dlg is not d1, 5)
d3 = fd._mail_dlg
chk(d3 is not d1 and d3 is not None and d3.files() == [str(P_JPG)], "F 이미 보낸 창이면 새 창", str(d3.files() if d3 else None))
if d3 is not None:
    d3.close()
d1.close()
# 명함에 추가 흐름 중 온 'add' — 줄에 두었다가 흐름이 끝난 뒤
CALLED = []
fd.add_flow, fd.add_busy = True, True
fd.add_from_viewer = lambda paths: (CALLED.append((bool(getattr(fd, "add_busy", False)), list(paths))), True)[1]
second("add", [str(P_JPG)])
pump(timeout=1.5)
chk(not CALLED, "F 명함에 추가 흐름 중 온 일은 바로 하지 않음(차례 줄)", str(CALLED))
fd.add_busy = False
if hasattr(fd, "_flow_end"):
    fd._flow_end()
else:
    fd.add_flow = False
pump(lambda: CALLED, 3)
chk(CALLED == [(False, [str(P_JPG)])], "F 흐름이 끝난 뒤 이어서 함", str(CALLED))
del fd.add_from_viewer
# 일 처리 예외 — 기록하고 창은 그대로
real_mfv = fd.mail_from_viewer
fd.mail_from_viewer = lambda paths: 1 / 0
HOOKED.clear()
second("mail", [str(SMALL)])
pump(lambda: HOOKED, 3)
chk(HOOKED and isinstance(HOOKED[0], ZeroDivisionError) and fd.isVisible(), "F 일 처리 예외는 기록(excepthook)·창 그대로", str(HOOKED))
del fd.mail_from_viewer
# [권한 받기(다시 연결)] — 261205-15 덧
d, n = one_send("403scope")
chk(d.btn_regrant.isVisible(), "F '권한 없음' 이면 [권한 받기] 보임")
LOGIN = []
_login = A.login


def fake_login(cid, sec, drive=False, open_url=None, cancel=None, gmail=False, **k):
    LOGIN.append((cid, bool(drive), bool(gmail)))
    A.token_path().write_text(GMAIL_TOKEN, encoding="utf-8")
    return "me@example.com"


A.login = fake_login
MODE["gmail"] = "ok"
d._st.meta_set("gsync_gmail", False)
d.btn_regrant.click()
pump(lambda: LOGIN and d._login is None, 10)
A.login = _login
chk(LOGIN and LOGIN[0][2] is True and LOGIN[0][0] == "cid.apps.example.com", "F [권한 받기] — Gmail 범위로 다시 로그인", str(LOGIN))
chk(bool(d._st.meta_get("gsync_gmail")), "F [권한 받기] — 'Gmail 로 파일 보내기' 켬")
chk("다시 누르" in d.lbl_status.text() and not d.btn_regrant.isVisible() and d.btn_send.isEnabled(),
    "F 권한을 받으면 '[보내기] 를 다시' ·같은 창에서 보낼 수 있음", d.lbl_status.text())
n0 = gmail_posts()
d.send()
pump(lambda: d.result_info is not None and not (d.result_info or {}).get("error") or gmail_posts() > n0, 30)
pump(timeout=0.3)
chk(gmail_posts() - n0 == 1, "F 권한 받은 뒤 같은 창에서 한 통", str(d.result_info))
d.close()
# PolyCardex 도 네이티브 크래시 기록
import main as M
SEEN = []
M._install_crash_log = lambda *a: SEEN.append(a)
SA.run = lambda *a, **k: 0
try:
    M._run_bizcard(app)
except Exception as e:
    SEEN.append(("err", repr(e)))
chk(SEEN and SEEN[0] == ("crash_bizcard.log",), "F --bizcard 길이 crash_bizcard.log 를 연다", str(SEEN))
chk(len(BOXES) == N_BOX, "G 드라이브로 갈 파일이 없으면 경고 없음(E·F 보내기)", str(len(BOXES) - N_BOX))

# ════════ H 261205-29 (점검 261205-27 H1) — 공개 드라이브 파일이 메일 없이 남지 않게 ════════
print("=== H 실패 때 드라이브 파일 지움·보내는 중 닫기 ===")
A._MEM.clear()
A.token_path().write_text(json.dumps({"refresh": "dpapi:FAKE", "email": "me@example.com",
                                      "scopes": [A.SCOPE_CONTACTS, A.SCOPE_DRIVE, A.SCOPE_GMAIL]}), encoding="utf-8")
A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)
MS.ATTACH_MAX = MS_SMALL_MAX                                        # 큰 도면은 드라이브로
ANSWER["q"] = QMessageBox.StandardButton.Yes


def big_send(mode):
    MODE["gmail"] = mode
    d = fd.mail_from_viewer([str(SMALL), str(BIG)])
    d.lst_left.item(0).setSelected(True)
    d.add_selected()
    n0 = len(REQ)
    d.send()
    return d, n0


def new_reqs(n0, method):
    return [r for r in REQ[n0:] if r[0] == method]


d, n0 = big_send("403scope")
pump(lambda: d.result_info is not None, 30)
pump(timeout=0.3)
dels = [r[1] for r in new_reqs(n0, "DELETE")]
chk((d.result_info or {}).get("error") == "perm", "H (준비) Gmail 403 — 보내기 실패", str(d.result_info))
chk(len(dels) == 1 and dels[0].startswith("/drive/v3/files/FILE"), "H 보내기가 실패하면 이번에 올린 드라이브 파일(공개)을 지운다",
    str(dels))
d.close()
GA.HTTP_TIMEOUT, GA.RETRY_WAITS = 30, (0.05, 0.05, 0.05)
d, n0 = big_send("500")
pump(lambda: d.result_info is not None, 30)
pump(timeout=0.3)
chk((d.result_info or {}).get("error") == "unknown" and not new_reqs(n0, "DELETE"),
    "H 보냈는지 모르면(5xx) 지우지 않는다 — 메일이 갔으면 링크가 살아 있어야", str((d.result_info, new_reqs(n0, "DELETE"))))
d.close()
chk(BOXES and "누구나" in BOXES[-1]["text"], "H 드라이브 경고 창에 '링크가 있는 누구나 볼 수 있다'(명함 SOT §5.34 '개인정보')",
    BOXES[-1]["text"] if BOXES else "")

# 보내는 중 — 보내기 창을 닫고, 명함찾기도 닫으려 함
d, n0 = big_send("slow")                                     # 2.5초 늦게 성공
pump(lambda: d._worker is not None and bool(new_reqs(n0, "PUT")), 10)
d.close()                                                   # '보내는 중 — 닫을까요?' [예]
pump(timeout=0.1)
chk(not d.isVisible(), "H (준비) 보내는 중 보내기 창 닫힘")
ANSWER["q"] = QMessageBox.StandardButton.No
ASKED.clear()
fd.close()
pump(timeout=0.2)
chk(fd.isVisible() and ASKED and "보내는 중" in ASKED[-1], "H 보내는 중 명함찾기를 닫으면 묻는다 — [아니요] 면 창 그대로",
    str((fd.isVisible(), ASKED[-1:])))
ANSWER["q"] = QMessageBox.StandardButton.Yes
fd.close()
pump(timeout=0.2)
chk(fd.isVisible() and fd._st is not None, "H [예] — 보내기가 끝날 때까지는 창·명함 DB 그대로", str(fd.isVisible()))
pump(lambda: d.result_info is not None, 30)
pump(lambda: not fd.isVisible(), 5)
chk(not (d.result_info or {}).get("error") and len([r for r in REQ[n0:] if "/gmail/" in r[1]]) == 1,
    "H 창을 닫으려 해도 메일은 끝까지 한 통", str(d.result_info))
chk("보냈습니다" in (getattr(fd, "flash_text", "") or ""), "H 보내기 창을 닫은 뒤 끝나면 결과를 명함찾기 아래 줄에",
    str(getattr(fd, "flash_text", None)))
chk(not fd.isVisible(), "H [예] — 보내기가 끝나면 명함찾기가 닫힌다")
MODE["gmail"] = "ok"

# ════════ I 261205-40 (점검 261205-39 H1·L6, 점검 261205-27 M1~M4) ════════
print("=== I 보내기 창 여럿·미룬 닫기 뒤 실패·드라이브 단계 갈래·Esc·닫은 창 지우기·덩어리 올리기 ===")
from PyQt6 import sip
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtTest import QTest


def new_fd():
    f = FD.BizcardFindDialog(None, db=db, host=Host())
    f._bz_folder = str(FOLD)
    f.resize(1100, 760)
    f.show()
    pump(lambda: f.table.rowCount() == 4, 10)
    return f


def gone(w):
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    return sip.isdeleted(w)


def pick(d):
    d.lst_left.item(0).setSelected(True)
    d.add_selected()


def start(f, files, mode):
    MODE["gmail"] = mode
    ANSWER["q"] = QMessageBox.StandardButton.Yes
    d = f.mail_from_viewer(files)
    pick(d)
    d.send()
    pump(lambda: d._worker is not None, 5)
    return d


A._MEM["access"] = ("ACCESS-FAKE", time.time() + 3600)
MS.ATTACH_MAX = 10 ** 9
fdi = new_fd()
# H1 — 앞 창이 보내는 중일 때 새 창이 생겨도, 닫기 확인은 앞 창을 본다
d1 = start(fdi, [str(SMALL)], "slow")
d2 = fdi.mail_from_viewer([str(P_JPG)])
chk(d2 is not None and d2 is not d1, "I (준비) 앞 창이 보내는 중이면 새 보내기 창")
d1.close()                                                     # [예] — 보내기는 끝까지
pump(timeout=0.1)
ANSWER["q"] = QMessageBox.StandardButton.No
ASKED.clear()
fdi.close()
pump(timeout=0.2)
chk(fdi.isVisible() and ASKED and "보내는 중" in ASKED[-1],
    "I 새 창이 생겨도 앞 창이 보내는 중이면 명함찾기 닫기를 묻는다(점검 261205-39 H1)", str((fdi.isVisible(), ASKED[-1:])))
if not fdi.isVisible():
    fdi = new_fd()
pump(lambda: d1.result_info is not None, 30)
pump(timeout=0.3)
chk(not (d1.result_info or {}).get("error"), "I (준비) 앞 창 보내기 끝", str(d1.result_info))
chk(gone(d1), "I 보내는 중에 닫은 보내기 창은 끝난 뒤 지운다(점검 261205-27 M2)")
# M3 — Esc 도 같은 길(크기 기억·보내는 중 확인)
if not sip.isdeleted(d2):
    d2.resize(905, 655)
    pump(timeout=0.1)
    QTest.keyClick(d2, Qt.Key.Key_Escape)
    pump(timeout=0.1)
    win = fdi._store().meta_get("mail_window", {}) or {}
    chk(not d2.isVisible() and win.get("w") == 905, "I Esc 로 닫아도 크기 기억(점검 261205-27 M3)", str(win))
    chk(gone(d2), "I 닫은 보내기 창은 지운다(열 때마다 숨은 창이 쌓이지 않게, M2)")
d3 = start(fdi, [str(SMALL)], "slow")
ANSWER["q"] = QMessageBox.StandardButton.No
ASKED.clear()
QTest.keyClick(d3, Qt.Key.Key_Escape)
pump(timeout=0.1)
chk(d3.isVisible() and ASKED and "보내는 중" in ASKED[-1], "I 보내는 중 Esc 도 묻는다 — [아니요] 면 그대로(M3)",
    str((d3.isVisible(), ASKED[-1:])))
ANSWER["q"] = QMessageBox.StandardButton.Yes
pump(lambda: d3.result_info is not None, 30)
d3.close()
# L6 — 미룬 닫기 뒤 보내기가 실패하면 닫지 않고 다시 묻는다
d4 = start(fdi, [str(SMALL)], "slow403")
d4.close()
pump(timeout=0.1)
fdi.close()                                                    # [예] — 끝나면 닫기
ANSWER["q"] = QMessageBox.StandardButton.No
ASKED.clear()
pump(lambda: d4.result_info is not None, 30)
pump(timeout=0.5)
chk(fdi.isVisible() and ASKED and "닫을까요" in ASKED[-1] and "권한" in ASKED[-1],
    "I 미룬 닫기 뒤 보내기가 실패하면 실패 글과 함께 다시 묻는다 — [아니요] 면 그대로(점검 261205-39 L6)",
    str((fdi.isVisible(), ASKED[-1:])))
ANSWER["q"] = QMessageBox.StandardButton.Yes
if fdi.isVisible():
    fdi.close()
    pump(lambda: not fdi.isVisible(), 3)
    chk(not fdi.isVisible(), "I 실패를 본 뒤 [예] 면 닫힌다")
fdi = new_fd()
# M1 — 드라이브 단계의 403 은 Gmail 안내가 아니라 드라이브 갈래
MS.ATTACH_MAX = MS_SMALL_MAX
for mode, why, word in (("403cfg", "drive_off", "Drive API"), ("403scope", "drive", "드라이브")):
    MODE["drive"] = mode
    n0 = len(REQ)
    d = start(fdi, [str(BIG)], "ok")
    pump(lambda: d.result_info is not None, 30)
    txt = d.lbl_status.text()
    chk((d.result_info or {}).get("error") == why and word in txt and "Gmail" not in txt
        and not [r for r in REQ[n0:] if "/gmail/" in r[1]],
        "I 드라이브 올림 단계 403 %s → '%s' 갈래(Gmail 안내 아님, 점검 261205-27 M1)" % (mode, why), str((d.result_info, txt)))
    d.close()
MODE["drive"] = ""
# M4 — 큰 파일은 덩어리(Content-Range)로 이어 올린다
GA.UPLOAD_CHUNK = 2048
n0, r0 = len(REQ), len(RANGES)
d = start(fdi, [str(BIG)], "ok")
pump(lambda: d.result_info is not None, 30)
puts, rng, whole = new_reqs(n0, "PUT"), RANGES[r0:], BIG.read_bytes()
chk(not (d.result_info or {}).get("error") and len(puts) == (len(whole) + 2047) // 2048 > 1
    and b"".join(p[2] for p in puts) == whole and rng[:1] == ["bytes 0-2047/%d" % len(whole)],
    "I 큰 파일은 덩어리로 이어 올린다 — 파일 전체를 한 번에 읽지 않음(점검 261205-27 M4)",
    str((d.result_info, len(puts), rng[:3])))
d.close()

# ════════ J 261205-59 (점검 261205-47 L8) — 화면 문구의 한도는 ATTACH_MAX 에서 ════════
print("=== J 한도 문구 ===")
MS.ATTACH_MAX = 30_000_000
n_box = len(BOXES)
ANSWER["q"] = QMessageBox.StandardButton.No
MD.ask_drive(None, "head", [str(BIG)])
bt = BOXES[-1]["text"] if len(BOXES) > n_box else ""
_split = MS.split_attach
MS.split_attach = lambda files, *a, **k: ([], [str(f) for f in files])   # 모두 드라이브로(툴팁 보기 — 한도 값은 그대로)
dw = fdi.mail_from_viewer([str(BIG)])
tips = [dw.lst_files.item(i).toolTip() for i in range(dw.lst_files.count())]
MS.split_attach = _split
dw.close()
texts = [MD._why_text("drive"), MD._why_text("drive_off"), bt] + [t for t in tips if t]
chk(all("30MB" in t and "25MB" not in t and "{" not in t for t in texts) and len(texts) == 4,
    "J 한도 문구(드라이브 권한·Drive API·경고 창·첨부 툴팁)는 ATTACH_MAX 에서(수정 전 25MB 고정, 점검 261205-47 L8)", str(texts))
chk(all("원본 합 약 21MB" in MD._why_text(w) for w in ("drive", "drive_off")),
    "J '드라이브 권한 없음'·'Drive API 꺼짐' 은 원본 기준 숫자도 — 원본 약 18MB 부터 드라이브로 가는데 25MB 만 보였다(점검 261205-61 M9)",
    str([MD._why_text(w)[:60] for w in ("drive", "drive_off")]))
chk("25" not in bt.split("나눠")[-1][:30] and "21" in bt.split("나눠")[-1][:30],
    "J 경고 창 '나눠 보내기' 안내는 원본 크기(인코딩 전 약 3/4)로", bt.split("나눠")[-1][:40])
MS.ATTACH_MAX = 25_000_000
finish()
